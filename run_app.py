import os
import sys
import streamlit.web.cli as stcli

def main():
    # If bundled by PyInstaller, sys._MEIPASS holds the temp extraction directory
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    
    candidates = [
        os.path.join(base_path, "Streamlit", "App.py"),
        os.path.join(base_path, "App.py"),
        os.path.join(os.getcwd(), "Streamlit", "App.py"),
        os.path.join(os.getcwd(), "App.py"),
    ]
    app_path = next((c for c in candidates if os.path.exists(c)), candidates[0])
    
    # Simulate the `streamlit run App.py` command
    sys.argv = ["streamlit", "run", app_path, "--global.developmentMode=false", "--server.port=6767"]
    
    sys.exit(stcli.main())

if __name__ == "__main__":
    main()
