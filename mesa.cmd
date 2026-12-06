@echo off
REM Atalhos para a mesa de agentes LLM.
REM   mesa.cmd start [mesa] [jogos]        -> dispara uma mesa nomeada
REM   mesa.cmd combinar A B C D            -> mesa ad-hoc com 4 decks
REM   mesa.cmd sweep [n] [jogos]           -> n variacoes de decks, em sequencia
REM   mesa.cmd listar                      -> mesas e decks disponiveis
REM   mesa.cmd status                      -> status das mesas
REM   mesa.cmd tabuleiro                   -> tabuleiro ao vivo da mesa que roda
REM   mesa.cmd stop                        -> para a mesa
REM   mesa.cmd log                         -> ultimas decisoes
REM
REM Mesas: quatro | vren | original | cemiterio | magias | terreno
REM         artefato | tokens | dreno | agressao | contra
setlocal
set PY=C:\Users\Italo\projects\card-forge-mcp-venv\Scripts\python.exe
set DIR=C:\Users\Italo\projects\card-forge-mcp
set CMD=%~1
if "%CMD%"=="" set CMD=status

if /I "%CMD%"=="start" goto :start
if /I "%CMD%"=="combinar" goto :combinar
if /I "%CMD%"=="sweep" goto :sweep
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

:combinar
rem mesa.cmd combinar Obosh Mizzix Tocasia Sengir [jogos]
set GAMES=%~6
if "%GAMES%"=="" set GAMES=2
pushd "%DIR%"
"%PY%" scripts\run_mesa.py --combinar %~2 %~3 %~4 %~5 --games %GAMES%
popd
goto :eof

:sweep
set N=%~2
if "%N%"=="" set N=5
set GAMES=%~3
if "%GAMES%"=="" set GAMES=1
echo gerando %N% variacoes de decks (uma apos a outra)...
pushd "%DIR%"
"%PY%" scripts\run_mesa.py --sweep %N% --games %GAMES%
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
