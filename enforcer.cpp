#include <windows.h>
#include <tlhelp32.h>
#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <chrono>
#include <algorithm>
#include <thread>

std::wstring toLowerCase(std::wstring str) {
    std::transform(str.begin(), str.end(), str.begin(), ::towlower);
    return str;
}

// Gets the directory where enforcer.exe is located so config.json is always found on boot
std::string getConfigPath() {
    char buffer[MAX_PATH];
    GetModuleFileNameA(NULL, buffer, MAX_PATH);
    std::string exePath(buffer);
    size_t lastSlash = exePath.find_last_of("\\/");
    if (lastSlash != std::string::npos) {
        return exePath.substr(0, lastSlash + 1) + "config.json";
    }
    return "config.json";
}

bool isAuthorized(const std::wstring& procName) {
    std::vector<std::wstring> whitelist = {
        // The Enforcer Itself
        L"enforcer.exe",

        // Educational / Authorized Apps
        L"code.exe", L"cmd.exe", L"powershell.exe",
        L"chrome.exe", L"firefox.exe", L"msedge.exe",
        L"python.exe", L"pythonw.exe",

        // Critical Windows OS Processes
        L"explorer.exe", L"svchost.exe", L"taskmgr.exe", L"conhost.exe",
        L"csrss.exe", L"smss.exe", L"wininit.exe", L"winlogon.exe",
        L"services.exe", L"lsass.exe", L"dwm.exe", L"fontdrvhost.exe",
        L"sihost.exe", L"ctfmon.exe", L"runtimebroker.exe", L"wmiprvse.exe",
        L"searchapp.exe", L"searchhost.exe", L"startmenuexperiencehost.exe"
    };
    for (const auto& allowed : whitelist) {
        if (procName == allowed) return true;
    }
    return false;
}

// Parses strings inside "blocked_sites": [ "a.com", "b.com" ]
std::vector<std::string> parseBlockedSites(const std::string& content) {
    std::vector<std::string> sites;
    size_t keyPos = content.find("\"blocked_sites\"");
    if (keyPos == std::string::npos) return sites;

    size_t openBracket = content.find('[', keyPos);
    size_t closeBracket = content.find(']', openBracket);
    if (openBracket == std::string::npos || closeBracket == std::string::npos) return sites;

    std::string arrayStr = content.substr(openBracket + 1, closeBracket - openBracket - 1);
    size_t pos = 0;
    while (pos < arrayStr.size()) {
        size_t q1 = arrayStr.find('"', pos);
        if (q1 == std::string::npos) break;
        size_t q2 = arrayStr.find('"', q1 + 1);
        if (q2 == std::string::npos) break;
        sites.push_back(arrayStr.substr(q1 + 1, q2 - q1 - 1));
        pos = q2 + 1;
    }
    return sites;
}

void flushDns() {
    system("ipconfig /flushdns >nul 2>&1");
}

void setWebsiteLockdown(bool blockEnabled, const std::vector<std::string>& sites) {
    const std::string hostsPath = "C:\\Windows\\System32\\drivers\\etc\\hosts";
    const std::string startMarker = "# CanvasLockdown Start";
    const std::string endMarker = "# CanvasLockdown End";

    std::ifstream inFile(hostsPath);
    std::string existing;
    if (inFile.is_open()) {
        existing.assign((std::istreambuf_iterator<char>(inFile)), std::istreambuf_iterator<char>());
        inFile.close();
    }

    // Strip any prior CanvasLockdown block so pausing or unlocking cleanly removes blocks
    std::string cleaned;
    std::istringstream iss(existing);
    std::string line;
    bool insideBlock = false;
    while (std::getline(iss, line)) {
        if (line.find(startMarker) != std::string::npos) {
            insideBlock = true;
            continue;
        }
        if (line.find(endMarker) != std::string::npos) {
            insideBlock = false;
            continue;
        }
        if (!insideBlock) {
            cleaned += line + "\n";
        }
    }

    std::string desired = cleaned;
    if (blockEnabled && !sites.empty()) {
        if (!desired.empty() && desired.back() != '\n') {
            desired += "\n";
        }
        desired += startMarker + "\n";
        for (const auto& site : sites) {
            if (!site.empty()) {
                desired += "0.0.0.0 " + site + "\n";
            }
        }
        desired += endMarker + "\n";
    }

    bool hadBlock = (existing.find(startMarker) != std::string::npos);
    if (desired != existing) {
        std::ofstream outFile(hostsPath, std::ios::trunc);
        if (outFile.is_open()) {
            outFile << desired;
            outFile.close();
            flushDns();
            std::cout << (blockEnabled ? "Website lockdown ACTIVE (hosts updated & DNS flushed)."
                                       : "Website lockdown LIFTED (hosts cleaned & DNS flushed).")
                      << std::endl;
        }
    } else if (!blockEnabled && hadBlock) {
        // Fallback cleanup if a block marker was left behind
        std::ofstream outFile(hostsPath, std::ios::trunc);
        if (outFile.is_open()) {
            outFile << cleaned;
            outFile.close();
            flushDns();
            std::cout << "Website lockdown LIFTED (cleaned leftover hosts entries)." << std::endl;
        }
    }
}

void enforceLockdown() {
    HANDLE hSnap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (hSnap == INVALID_HANDLE_VALUE) return;

    PROCESSENTRY32W pe32;
    pe32.dwSize = sizeof(PROCESSENTRY32W);

    if (Process32FirstW(hSnap, &pe32)) {
        do {
            std::wstring procName = toLowerCase(pe32.szExeFile);

            if (pe32.th32ProcessID == 0 || pe32.th32ProcessID == 4) continue;

            if (!isAuthorized(procName)) {
                HANDLE hProcess = OpenProcess(PROCESS_TERMINATE, FALSE, pe32.th32ProcessID);
                if (hProcess != NULL) {
                    TerminateProcess(hProcess, 9);
                    CloseHandle(hProcess);
                    std::wcout << L"Terminated unauthorized app: " << procName << std::endl;
                }
            }
        } while (Process32NextW(hSnap, &pe32));
    }
    CloseHandle(hSnap);
}

void checkConfigAndEnforce() {
    std::string configPath = getConfigPath();

    while (true) {
        std::ifstream configFile(configPath);
        if (configFile.is_open()) {
            std::string content((std::istreambuf_iterator<char>(configFile)), std::istreambuf_iterator<char>());

            bool isLocked = (content.find("\"is_locked\": true") != std::string::npos);

            size_t pausePos = content.find("\"pause_until\": ");
            long long pauseUntil = 0;
            try {
                if (pausePos != std::string::npos && pausePos + 15 < content.length()) {
                    std::string numStr = content.substr(pausePos + 15);
                    pauseUntil = std::stoll(numStr);
                }
            } catch (...) {
                // Ignore partial writes while Python updates config.json
            }

            auto now = std::chrono::system_clock::now();
            auto duration = now.time_since_epoch();
            long long currentTimestamp = std::chrono::duration_cast<std::chrono::seconds>(duration).count();

            // Automatically true when locked and unpaused, and false when paused or unlocked
            bool shouldEnforce = isLocked && (currentTimestamp > pauseUntil);
            std::vector<std::string> blockedSites = parseBlockedSites(content);

            setWebsiteLockdown(shouldEnforce, blockedSites);

            if (shouldEnforce) {
                enforceLockdown();
            }
        }
        std::this_thread::sleep_for(std::chrono::seconds(5));
    }
}

int main() {
    std::cout << "Starting C++ OS Enforcer Daemon..." << std::endl;
    checkConfigAndEnforce();
    return 0;
}