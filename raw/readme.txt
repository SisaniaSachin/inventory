#to run, open cmd, run below commands

cd invantory
node server.js

create agent.exe
pyinstaller --onefile --noconsole --icon="D:\software\v4\windows\vision.ico"  --add-data "D:\software\v4\windows\vision.png;." D:\software\v4\windows\agent.py

pyinstaller --onefile --noconsole --icon="D:\workspace\softwareinv\inventory\raw\v5\windows\vision.ico"  --add-data "D:\workspace\softwareinv\inventory\raw\v5\windows\vision.png;." D:\workspace\softwareinv\inventory\raw\v5\windows\agent.py

create updater.exe
pyinstaller --onefile --noconsole --icon="D:\software\v4\agent.ico" --add-data "D:\software\v4\agent.png;." "D:\software\v4\agent_updater.py"

pyinstaller --onefile --noconsole --icon="D:\workspace\softwareinv\inventory\raw\v5\windows\agent.ico" --add-data "D:\workspace\softwareinv\inventory\raw\v5\windows\agent.png;." "D:\workspace\softwareinv\inventory\raw\v5\windows\agent_updater.py"


folder name:
D:\workspace\softwareinv\inventory\raw\v5\agentinstaller
wix
candle installer.wxs
light installer.wixobj -o AgentInstaller.msi