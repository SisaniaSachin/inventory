#to run, open cmd, run below commands

cd invantory
node server.js

create agent.exe
pyinstaller --onefile --noconsole D:\software\v2\agent.py
pyinstaller --onefile --noconsole --icon="D:\software\v3\vision.ico"  --add-data "D:\software\v3\vision.png;." D:\software\v3\agent.py
pyinstaller --onefile --noconsole --icon="D:\software\v4\windows\vision.ico"  --add-data "D:\software\v4\windows\vision.png;." D:\software\v4\windows\agent.py

pyinstaller --onefile --noconsole --icon="D:\software\v5\windows\vision.ico"  --add-data "D:\software\v5\windows\vision.png;." D:\software\v5\windows\agent.py

create updater.exe
pyinstaller --onefile --noconsole --icon="D:\software\agent.ico" --add-data "D:\software\agent.png;." "D:\software\agent_updater2.py"

pyinstaller --onefile --noconsole --icon="D:\software\v2\agent.ico" --add-data "D:\software\v2\agent.png;." "D:\software\v2\agent_updater.py"

pyinstaller --onefile --noconsole --icon="D:\software\v3\agent.ico" --add-data "D:\software\v3\agent.png;." "D:\software\v3\agent_updater.py"

pyinstaller --onefile --noconsole --icon="D:\software\v4\agent.ico" --add-data "D:\software\v4\agent.png;." "D:\software\v4\agent_updater.py"


wix
candle installer.wxs
light installer.wixobj -o AgentInstaller.msi