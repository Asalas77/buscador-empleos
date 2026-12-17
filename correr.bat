@echo off
rem Corrida completa: consulta los portales y regenera reporte.html.
rem Pensado para el Programador de tareas de Windows (ver README).
cd /d "%~dp0"
if not exist logs mkdir logs
echo ==== %date% %time% >> logs\corridas.log
python -m avisos correr >> logs\corridas.log 2>&1
python -m avisos reporte >> logs\corridas.log 2>&1
