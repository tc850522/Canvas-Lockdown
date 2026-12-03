import tkinter as tk
from tkinter import messagebox
import requests
import threading
import time
import json
import os
import sys
from datetime import datetime, timedelta
import subprocess

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
ENFORCER_PATH = os.path.join(BASE_DIR, "enforcer.exe")

DEFAULT_BLOCKED_SITES = [
    "coolmathgames.com",
    "www.coolmathgames.com",
    "roblox.com",
    "www.roblox.com",
    "youtube.com",
    "www.youtube.com",
    "tiktok.com",
    "www.tiktok.com",
    "twitch.tv",
    "www.twitch.tv",
]


class CanvasLockdownApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Canvas Homework Enforcer")
        self.root.geometry("430x700")

        # State variables
        self.is_locked = False
        self.is_confirmed = False
        self.is_paused = False
        self.pause_until = 0
        self.startup_registered = False
        self.running = True
        self.enforcer_proc = None
        self.blocked_sites = list(DEFAULT_BLOCKED_SITES)

        # Thread-safe cached settings
        self.domain = ""
        self.token = ""
        self.days_or_date = "0"

        self.build_gui()
        has_saved_config = self.load_config()

        # Automatically resume enforcing & polling on PC startup if config exists
        if has_saved_config:
            self.root.after(500, self.auto_resume)

    def build_gui(self):
        tk.Label(self.root, text="Canvas Domain (e.g., https://canvas.edu):").pack(pady=(8, 2))
        self.domain_entry = tk.Entry(self.root, width=42)
        self.domain_entry.pack()

        tk.Label(self.root, text="API Access Token:").pack(pady=(8, 2))
        self.token_entry = tk.Entry(self.root, width=42, show="*")
        self.token_entry.pack()

        tk.Label(self.root, text="API Token Expiration Date (YYYY-MM-DD):").pack(pady=(8, 2))
        self.expire_entry = tk.Entry(self.root, width=22)
        self.expire_entry.pack()

        tk.Label(self.root, text="Lockdown if due within (Days OR YYYY-MM-DD):").pack(pady=(8, 2))
        self.days_entry = tk.Entry(self.root, width=22)
        self.days_entry.pack()

        # Blocked Websites Section
        sites_frame = tk.LabelFrame(self.root, text="Blocked Websites During Lockdown", padx=8, pady=6)
        sites_frame.pack(pady=10, padx=14, fill=tk.X)

        add_row = tk.Frame(sites_frame)
        add_row.pack(fill=tk.X, pady=(0, 5))

        self.site_entry = tk.Entry(add_row)
        self.site_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        self.site_entry.bind("<Return>", lambda event: self.add_blocked_site())

        self.add_site_btn = tk.Button(add_row, text="Add", width=8, command=self.add_blocked_site)
        self.add_site_btn.pack(side=tk.RIGHT)

        list_row = tk.Frame(sites_frame)
        list_row.pack(fill=tk.X)

        scrollbar = tk.Scrollbar(list_row, orient=tk.VERTICAL)
        self.sites_listbox = tk.Listbox(
            list_row,
            height=6,
            selectmode=tk.EXTENDED,
            yscrollcommand=scrollbar.set
        )
        scrollbar.config(command=self.sites_listbox.yview)
        self.sites_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.remove_site_btn = tk.Button(
            sites_frame,
            text="Remove Selected",
            command=self.remove_selected_sites
        )
        self.remove_site_btn.pack(pady=(5, 0))

        self.confirm_btn = tk.Button(
            self.root,
            text="Confirm & Start Enforcer",
            command=self.start_enforcer,
            bg="lightblue"
        )
        self.confirm_btn.pack(pady=10)

        self.status_label = tk.Label(
            self.root,
            text="Status: Waiting for Input",
            fg="gray",
            font=("Arial", 14, "bold")
        )
        self.status_label.pack(pady=6)

        self.pause_btn = tk.Button(
            self.root,
            text="Pause Lockdown (1 Hour)",
            command=self.toggle_pause,
            state=tk.DISABLED
        )
        self.pause_btn.pack(pady=6)

    def normalize_domain(self, raw_site):
        """Extracts a clean hostname from user input (handles URLs with http/https/paths)."""
        site = raw_site.strip().lower()
        if "://" in site:
            site = site.split("://", 1)[1]
        site = site.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].strip()
        if ":" in site:
            site = site.split(":", 1)[0]
        return site.strip(".")

    def refresh_sites_listbox(self):
        self.sites_listbox.delete(0, tk.END)
        for site in self.blocked_sites:
            self.sites_listbox.insert(tk.END, site)

    def add_blocked_site(self):
        clean_host = self.normalize_domain(self.site_entry.get())
        if not clean_host or "." not in clean_host or " " in clean_host:
            messagebox.showwarning("Invalid Domain", "Enter a valid website domain (e.g., coolmathgames.com).")
            return

        candidates = [clean_host]
        if clean_host.startswith("www."):
            bare = clean_host[4:]
            if bare:
                candidates.append(bare)
        else:
            candidates.append(f"www.{clean_host}")

        added = False
        for host in candidates:
            if host not in self.blocked_sites:
                self.blocked_sites.append(host)
                added = True

        self.site_entry.delete(0, tk.END)
        if added:
            self.refresh_sites_listbox()
            self.write_config()

    def remove_selected_sites(self):
        selected_indices = list(self.sites_listbox.curselection())
        if not selected_indices:
            return
        for idx in reversed(selected_indices):
            del self.blocked_sites[idx]
        self.refresh_sites_listbox()
        self.write_config()

    def parse_target_date(self, value_str):
        """Accepts either an integer number of days (e.g. '7') or a date ('YYYY-MM-DD')."""
        today = datetime.now().astimezone().date()
        if value_str.isdigit():
            return today + timedelta(days=int(value_str))
        try:
            return datetime.strptime(value_str, "%Y-%m-%d").date()
        except ValueError:
            return None

    def load_config(self):
        """Loads saved inputs and prior lock state from config.json."""
        if os.path.exists(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, "r") as f:
                    config_data = json.load(f)

                self.is_locked = bool(config_data.get("is_locked", False))
                self.pause_until = int(config_data.get("pause_until", 0))
                self.startup_registered = bool(config_data.get("startup_registered", False))

                if isinstance(config_data.get("blocked_sites"), list):
                    self.blocked_sites = [
                        str(s).strip().lower() for s in config_data["blocked_sites"] if str(s).strip()
                    ]

                if "domain" in config_data:
                    self.domain = config_data["domain"]
                    self.domain_entry.insert(0, config_data["domain"])
                if "token" in config_data:
                    self.token = config_data["token"]
                    self.token_entry.insert(0, config_data["token"])
                if "expire_date" in config_data:
                    self.expire_entry.insert(0, config_data["expire_date"])
                if "days" in config_data:
                    self.days_or_date = str(config_data["days"])
                    self.days_entry.insert(0, self.days_or_date)
                else:
                    self.days_entry.insert(0, "0")

                self.refresh_sites_listbox()

                if self.pause_until > time.time():
                    self.is_paused = True
                    self.status_label.config(text="Status: PAUSED (1 Hour)", fg="orange")
                    self.pause_btn.config(text="Unpause Lockdown", state=tk.NORMAL)
                elif self.is_locked:
                    self.update_ui_state()

                return bool(
                    config_data.get("domain")
                    and config_data.get("token")
                    and config_data.get("expire_date")
                )
            except Exception as e:
                print(f"Failed to load config: {e}")
        else:
            self.days_entry.insert(0, "0")

        self.refresh_sites_listbox()
        return False

    def auto_resume(self):
        """Starts the enforcer and Canvas polling automatically after boot."""
        self.start_enforcer(silent_on_error=True)

    def write_config(self):
        """Writes the current state AND the user's text inputs to config.json."""
        domain_val = self.domain or self.domain_entry.get().strip().rstrip("/")
        token_val = self.token or self.token_entry.get().strip()
        days_val = self.days_or_date if self.is_confirmed else (self.days_entry.get().strip() or "0")

        config_data = {
            "is_locked": self.is_locked,
            "pause_until": self.pause_until,
            "startup_registered": self.startup_registered,
            "blocked_sites": self.blocked_sites,
            "domain": domain_val,
            "token": token_val,
            "expire_date": self.expire_entry.get().strip(),
            "days": days_val
        }
        try:
            with open(CONFIG_PATH, "w") as f:
                json.dump(config_data, f, indent=4)
        except Exception as e:
            print(f"Config write error: {e}")

    def register_startup_tasks(self, silent_on_error=False):
        """Registers elevated logon startup tasks for enforcer.exe and this script."""
        if os.name != "nt" or self.startup_registered:
            return

        script_path = os.path.abspath(__file__)
        pythonw_candidate = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        python_exe = pythonw_candidate if os.path.exists(pythonw_candidate) else sys.executable
        user_id = os.environ.get("USERNAME", "")
        if not user_id:
            return

        ps_script = f"""
$ProjectDir = "{BASE_DIR}"
$PythonExe = "{python_exe}"
$ScriptPath = "{script_path}"
$UserId = "{user_id}"
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Highest
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Seconds 0)

if (Test-Path "{ENFORCER_PATH}") {{
    $EnforcerAction = New-ScheduledTaskAction -Execute "{ENFORCER_PATH}" -WorkingDirectory $ProjectDir
    Register-ScheduledTask -TaskName "CanvasLockdownEnforcer" -Action $EnforcerAction -Trigger $Trigger -Principal $Principal -Settings $Settings -Force | Out-Null
}}

$GuiAction = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$ScriptPath`"" -WorkingDirectory $ProjectDir
Register-ScheduledTask -TaskName "CanvasLockdownGUI" -Action $GuiAction -Trigger $Trigger -Principal $Principal -Settings $Settings -Force | Out-Null
"""
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
                creationflags=subprocess.CREATE_NO_WINDOW,
                capture_output=True,
                text=True,
                timeout=20
            )
            if result.returncode == 0:
                self.startup_registered = True
                self.write_config()
            elif not silent_on_error:
                print(f"Startup task registration warning: {result.stderr.strip()}")
        except Exception as e:
            if not silent_on_error:
                print(f"Failed to register startup tasks: {e}")

    def is_enforcer_running(self):
        """Checks if enforcer.exe is already running (e.g. launched by Task Scheduler)."""
        try:
            output = subprocess.check_output(
                ["tasklist", "/FI", "IMAGENAME eq enforcer.exe"],
                creationflags=subprocess.CREATE_NO_WINDOW
            ).decode(errors="ignore")
            return "enforcer.exe" in output.lower()
        except Exception:
            return False

    def start_enforcer(self, silent_on_error=False):
        domain = self.domain_entry.get().strip().rstrip("/")
        token = self.token_entry.get().strip()
        days_or_date = self.days_entry.get().strip()
        expire_date = self.expire_entry.get().strip()

        if not domain or not token or not days_or_date or not expire_date:
            if not silent_on_error:
                messagebox.showwarning("Missing Input", "Please fill in all fields before confirming.")
            return

        target_date = self.parse_target_date(days_or_date)
        if target_date is None:
            if not silent_on_error:
                messagebox.showerror(
                    "Invalid Lookahead",
                    "Enter either a whole number of days (e.g., 7) or a date (YYYY-MM-DD)."
                )
            return

        try:
            exp_date_obj = datetime.strptime(expire_date, "%Y-%m-%d").date()
            if exp_date_obj < datetime.now().date():
                if not silent_on_error:
                    messagebox.showerror("Token Expired", "Your API token is already past its expiration date!")
                return
        except ValueError:
            if not silent_on_error:
                messagebox.showerror("Invalid Date", "Please format the expiration date as YYYY-MM-DD.")
            return

        # Keep cached settings in sync on every confirmation/update
        self.domain = domain
        self.token = token
        self.days_or_date = days_or_date
        self.write_config()

        if not self.startup_registered:
            self.register_startup_tasks(silent_on_error=silent_on_error)

        # Launch enforcer.exe silently without opening a console window
        if not self.is_enforcer_running() and (self.enforcer_proc is None or self.enforcer_proc.poll() is not None):
            try:
                self.enforcer_proc = subprocess.Popen(
                    [ENFORCER_PATH],
                    cwd=BASE_DIR,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
            except Exception as e:
                if not silent_on_error:
                    messagebox.showerror(
                        "Execution Error",
                        f"Failed to start enforcer.exe: {e}\nEnsure it is compiled and in the same folder."
                    )

        if not self.is_confirmed:
            self.is_confirmed = True
            self.confirm_btn.config(text="Update Settings & Re-check Now")
            self.api_thread = threading.Thread(target=self.poll_canvas_api, daemon=True)
            self.api_thread.start()
        else:
            threading.Thread(target=self.check_once, daemon=True).start()

    def toggle_pause(self):
        if not self.is_paused:
            self.pause_until = int(time.time()) + 3600
            self.is_paused = True
            self.status_label.config(text="Status: PAUSED (1 Hour)", fg="orange")
            self.pause_btn.config(text="Unpause Lockdown")
            self.write_config()
        else:
            self.pause_until = 0
            self.is_paused = False
            self.pause_btn.config(text="Pause Lockdown (1 Hour)")
            self.update_ui_state()
            self.write_config()

    def check_once(self):
        today = datetime.now().astimezone().date()
        target_date = self.parse_target_date(self.days_or_date)
        if target_date is None:
            return

        headers = {"Authorization": f"Bearer {self.token}"}
        url = f"{self.domain}/api/v1/planner/items"
        params = {
            "start_date": today.isoformat(),
            "end_date": (target_date + timedelta(days=1)).isoformat(),
            "per_page": 50
        }

        try:
            response = requests.get(url, headers=headers, params=params, timeout=10)
            if response.status_code == 200:
                items = response.json()
                self.evaluate_tasks(items, today, target_date)
            else:
                print(f"Canvas API returned status {response.status_code}: {response.text}")
        except Exception as e:
            print(f"API Error: {e}")

    def poll_canvas_api(self):
        while self.running and self.is_confirmed:
            self.check_once()
            time.sleep(60)

    def evaluate_tasks(self, items, today, target_date):
        needs_lockdown = False
        homework_types = {"assignment", "quiz", "discussion_topic", "sub_assignment"}

        print(f"\nChecking homework due between {today} and {target_date}...")

        for item in items:
            if "plannable_type" in item:
                if item.get("plannable_type") not in homework_types:
                    continue

                override = item.get("planner_override")
                if isinstance(override, dict) and override.get("marked_complete"):
                    continue

                subs = item.get("submissions")
                if isinstance(subs, dict) and subs.get("submitted"):
                    continue

                plannable = item.get("plannable", {})
                due_at_str = plannable.get("due_at") or item.get("plannable_date")
                name = plannable.get("title") or plannable.get("name") or "Unnamed Task"
            elif "assignment" in item and item["assignment"].get("due_at"):
                due_at_str = item["assignment"]["due_at"]
                name = item["assignment"].get("name", "Unnamed Assignment")
            else:
                continue

            if not due_at_str:
                continue

            utc_due_obj = datetime.fromisoformat(due_at_str.replace("Z", "+00:00"))
            local_due_obj = utc_due_obj.astimezone()
            local_due_date = local_due_obj.date()

            print(f" - Found: '{name}' | Local Due Date: {local_due_date}")

            if today <= local_due_date <= target_date:
                print(f"--> LOCKDOWN TRIGGERED by: '{name}' (Due: {local_due_obj})")
                needs_lockdown = True
                break

        if not needs_lockdown:
            print("--> No incomplete homework due in this window. System unlocked.")

        self.is_locked = needs_lockdown
        self.write_config()

        if not self.is_paused:
            self.root.after(0, self.update_ui_state)

    def update_ui_state(self):
        if self.is_paused and time.time() > self.pause_until:
            self.is_paused = False
            self.pause_until = 0
            self.pause_btn.config(text="Pause Lockdown (1 Hour)")

        if self.is_paused:
            return

        if self.is_locked:
            self.status_label.config(text="Status: LOCKED DOWN", fg="red")
            self.pause_btn.config(state=tk.NORMAL)
        else:
            self.status_label.config(text="Status: Unlocked", fg="green")
            self.pause_btn.config(state=tk.DISABLED)

    def on_closing(self):
        # Do NOT reset self.is_locked here so lock state persists across reboots
        self.running = False
        self.write_config()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = CanvasLockdownApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    root.mainloop()