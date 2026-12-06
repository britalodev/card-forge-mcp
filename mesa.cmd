@echo off
REM Atalhos para a mesa de agentes LLM.
REM   mesa.cmd status    -> status das mesas
REM   mesa.cmd tabuleiro -> tabuleiro ao vivo da mesa que roda
REM   mesa.cmd stop      -> para a mesa
REM   mesa.cmd log       -> ultimas decisoes
setlocal
set PY=C:\Users\Italo\projects\card-forge-mcp-venv\Scripts\python.exe
set DIR=C:\Users\Italo\projects\card-forge-mcp
set CMD=%~1
if "%CMD%"=="" set CMD=status
if /I "%CMD%"=="log" (
  for %%F in (dir /b /o-d "%USERPROFILE%\.local\share\mesa-llm\mesa-*.log") do (
    echo === %%F ===
    type "%%F"
    goto :eof
  )
  echo nenhum log encontrado
  goto :eof
)
pushd "%DIR%"
"%PY%" scripts\run_mesa.py --%CMD%
popd
