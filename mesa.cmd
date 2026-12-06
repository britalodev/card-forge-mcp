@echo off
REM Atalhos para a mesa de agentes LLM.
REM   mesa.cmd start [mesa] [jogos]  -> dispara a mesa (devolve na hora)
REM   mesa.cmd status                -> status das mesas
REM   mesa.cmd tabuleiro             -> tabuleiro ao vivo da mesa que roda
REM   mesa.cmd stop                  -> para a mesa
REM   mesa.cmd log                   -> ultimas decisoes
REM
REM Mesas: vren | original | quatro
setlocal
set PY=C:\Users\Italo\projects\card-forge-mcp-venv\Scripts\python.exe
set DIR=C:\Users\Italo\projects\card-forge-mcp
set CMD=%~1
if "%CMD%"=="" set CMD=status

if /I "%CMD%"=="start" goto :start
if /I "%CMD%"=="log" goto :log

pushd "%DIR%"
"%PY%" scripts\run_mesa.py --%CMD%
popd
goto :eof

:start
set MESA=%~2
if "%MESA%"=="" set MESA=quatro
set GAMES=%~3
if "%GAMES%"=="" set GAMES=2
echo iniciando a mesa '%MESA%' com %GAMES% partida(s)...
pushd "%DIR%"
"%PY%" scripts\run_mesa.py --mesa %MESA% --games %GAMES%
popd
goto :eof

:log
for %%F in (dir /b /o-d "%USERPROFILE%\.local\share\mesa-llm\mesa-*.log") do (
  echo === %%F ===
  type "%%F"
  goto :eof
)
echo nenhum log encontrado
goto :eof
