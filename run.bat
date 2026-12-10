@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py) || (set PY=python)
if not exist venv (
  echo Первый запуск: создаю окружение...
  %PY% -m venv venv
)
call venv\Scripts\activate.bat
echo Проверяю библиотеки. В первый раз это может занять 5-10 минут - не закрывайте окно...
pip install -r requirements.txt --disable-pip-version-check -q --progress-bar on
echo.
echo Запускаю Magic Room...
python magicroom.py
echo.
echo Magic Room закрыт.
pause
