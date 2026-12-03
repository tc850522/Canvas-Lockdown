# Canvas Homework Enforcer

**Canvas Homework Enforcer** checks your Canvas LMS assignments via the Canvas REST API and locks down your Windows system when incomplete homework is due within your chosen lookahead window. During an active lockdown, a C++ background daemon (`enforcer.exe`) terminates unauthorized applications outside an allowed schoolwork/OS whitelist and blocks distracting websites via the `hosts` file until your work is done or you pause the lockdown for one hour.

## 🔑 How to Get a Canvas Access Token
To allow the application to securely check your upcoming homework, you must generate a personal access token directly from your Canvas account:

1. Log into your school's Canvas portal in your web browser.
2. Navigate to your **Account Settings**.
3. Scroll down to find the **Approved Integrations** section.
4. Click the **New Access Token** button.
5. Copy the generated token string and save it securely.

## 🚀 How to Run the Code

**Prerequisites:** Ensure you have Python installed, the `requests` library installed, and a C++ compiler (such as MinGW-w64) set up on your Windows system or VM.

### Step 1: Install Python Dependencies & Create the Desktop Shortcut
Open PowerShell and install `requests`:
```powershell
python -m pip install requests
```

If you have `setup.ps1` in your project folder, run it once to install dependencies, compile `enforcer.exe`, and create a **Canvas Lockdown** Desktop shortcut:
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

To create the **Canvas Lockdown** Desktop shortcut manually instead:
1. Right-click your Desktop and select **New → Shortcut**.
2. Set the target to your `pythonw.exe` (or `python.exe`) followed by the path to `canvas_lockdown.py` (for example: `"C:\Users\tobyc\AppData\Local\Python\pythoncore-3.15-64\pythonw.exe" "C:\project\Canvas-Lockdown\canvas_lockdown.py"`).
3. Name the shortcut **Canvas Lockdown**, set **Start in** to your project folder (`C:\project\Canvas-Lockdown`), and enable **Run as administrator** under **Properties → Shortcut → Advanced...**.

### Step 2: Compile the C++ Enforcer
Navigate to your project directory in PowerShell and compile `enforcer.cpp` into `enforcer.exe`:
```powershell
g++ -static -mwindows enforcer.cpp -o enforcer.exe
```
*(If you prefer a console window while debugging, omit `-mwindows` and run `g++ -static enforcer.cpp -o enforcer.exe`.)*

### Step 3: Launch the Application (As Administrator)
Because `enforcer.exe` requires elevated privileges to terminate unauthorized processes and update system restrictions, launch it with administrative rights:

1. Double-click your **Canvas Lockdown** Desktop shortcut (or open **Windows PowerShell (Admin)**, `cd` to your project folder, and run `python canvas_lockdown.py`).
2. Enter your Canvas domain, paste your Access Token, set your token expiration date, choose your lookahead days or target date, and manage your blocked websites.
3. Click **Confirm & Start Enforcer** to save `config.json`, launch `enforcer.exe`, and begin monitoring your system.