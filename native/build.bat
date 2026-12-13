@echo off
REM Builds native\bin\forensic_omp.exe with MSVC and OpenMP.
REM It needs Visual Studio Build Tools (Desktop development with C++).
setlocal EnableDelayedExpansion
set "HERE=%~dp0"
set "VCVARS="

where cl >nul 2>nul && goto :compile

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if exist "!VSWHERE!" (
  for /f "usebackq tokens=*" %%i in (`call "!VSWHERE!" -latest -products * -property installationPath`) do (
    if exist "%%i\VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=%%i\VC\Auxiliary\Build\vcvars64.bat"
  )
)
if not defined VCVARS (
  for %%r in ("%ProgramFiles(x86)%" "%ProgramFiles%") do for %%v in (18 2022 2019) do for %%e in (BuildTools Community Professional Enterprise) do (
    if not defined VCVARS if exist "%%~r\Microsoft Visual Studio\%%v\%%e\VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=%%~r\Microsoft Visual Studio\%%v\%%e\VC\Auxiliary\Build\vcvars64.bat"
  )
)
if not defined VCVARS (
  echo [build] Visual Studio C++ Build Tools not found. Install "Desktop development with C++".
  exit /b 1
)
echo [build] using !VCVARS!
call "!VCVARS!" >nul || exit /b 1

:compile
if not exist "%HERE%bin" mkdir "%HERE%bin"
cl /nologo /O2 /EHsc /std:c++17 /openmp /utf-8 "%HERE%forensic_omp.cpp" /Fo"%HERE%bin\\" /Fe"%HERE%bin\forensic_omp.exe" bcrypt.lib
if errorlevel 1 exit /b 1
cl /nologo /O2 /EHsc /std:c++17 /openmp /utf-8 "%HERE%forensic_carve.cpp" /Fo"%HERE%bin\\" /Fe"%HERE%bin\forensic_carve.exe"
if errorlevel 1 exit /b 1
del /q "%HERE%bin\*.obj" 2>nul
echo [build] OK: %HERE%bin\forensic_omp.exe and forensic_carve.exe
"%HERE%bin\forensic_omp.exe" --info
