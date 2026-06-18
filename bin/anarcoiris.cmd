@echo off
setlocal
set "IMAGE=anarcoiris:latest"
set "WORKDIR=%CD%"
set "ENV_MOUNT="
if exist "%WORKDIR%\.env" set "ENV_MOUNT=-v "%WORKDIR%\.env:/workspace/.env:ro""

docker run --rm %ENV_MOUNT% ^
  -v "%WORKDIR%:/workspace" ^
  --add-host=host.docker.internal:host-gateway ^
  -e OLLAMA_BASE_URL=http://host.docker.internal:11435/v1 ^
  %IMAGE% %*
