Set WshShell = CreateObject("WScript.Shell")
    WshShell.CurrentDirectory = "C:\Users\efehan\Desktop\staj-takip"
    WshShell.Run "cmd /c call C:\Users\efehan\anaconda3\Scripts\activate.bat && pythonw main.py", 0, False