// worker_daemon.cpp - FEAT-151: Warm-connection persistent worker daemon.
#include "pch.h"
#include "worker_daemon.h"
#include "worker_core.h"
#include "generic_api.h"
#include "generic_internal.h"
#include <fstream>
#include <sstream>

namespace {

bool write_daemon_state(const std::wstring &state_file, const J &payload) {
    if (state_file.empty())
        return true;
    const std::wstring tmp = state_file + L".tmp";
    {
        std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
        if (!out)
            return false;
        const std::string body = payload.dump(2);
        out.write(body.data(), static_cast<std::streamsize>(body.size()));
        out.flush();
        if (!out)
            return false;
    }
    return MoveFileExW(tmp.c_str(), state_file.c_str(),
                       MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0;
}

void remove_daemon_state(const std::wstring &state_file) {
    if (!state_file.empty())
        DeleteFileW(state_file.c_str());
}

bool read_pipe_line(HANDLE pipe, std::string &out_line) {
    out_line.clear();
    char buffer[4096];
    for (;;) {
        DWORD read_bytes = 0;
        BOOL ok = ReadFile(pipe, buffer, sizeof(buffer), &read_bytes, nullptr);
        if (read_bytes > 0) {
            out_line.append(buffer, read_bytes);
            auto pos = out_line.find('\n');
            if (pos != std::string::npos) {
                out_line.resize(pos);
                if (!out_line.empty() && out_line.back() == '\r')
                    out_line.pop_back();
                return true;
            }
            if (out_line.size() > 65536)
                return false;
        }
        if (!ok) {
            DWORD err = GetLastError();
            if (err == ERROR_MORE_DATA)
                continue;
            return !out_line.empty();
        }
    }
}

void write_pipe_json(HANDLE pipe, const J &payload) {
    std::string line = payload.dump() + "\n";
    DWORD written = 0;
    WriteFile(pipe, line.data(), static_cast<DWORD>(line.size()), &written, nullptr);
    FlushFileBuffers(pipe);
}

bool session_still_alive(std::string &connect_id_out) {
    ProConnectionId actual = {};
    ProError err = ProEngineerConnectIdGet(actual);
    if (err != PRO_TK_NO_ERROR)
        return false;
    connect_id_out = actual;
    return true;
}

} // namespace

int run_worker_daemon(const std::wstring &pipe_name, unsigned int idle_seconds,
                      const std::wstring &state_file) {
    if (pipe_name.empty())
        return 2;
    if (idle_seconds == 0)
        idle_seconds = 90;

    ProProcessHandle process = {};
    ProError conn_err = connect_creo(&process, 30);
    if (conn_err != PRO_TK_NO_ERROR)
        return 20;

    std::string connect_id;
    session_still_alive(connect_id);
    std::string session_fp = recovery_session_fingerprint();
    wchar_t exe_buf[MAX_PATH] = {};
    GetModuleFileNameW(nullptr, exe_buf, MAX_PATH);

    HANDLE connect_event = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    if (!connect_event) {
        ProEngineerDisconnect(&process, 15);
        return 21;
    }

    HANDLE pipe = CreateNamedPipeW(
        pipe_name.c_str(),
        PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
        PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT, 1, 65536, 65536, 0, nullptr);
    if (pipe == INVALID_HANDLE_VALUE) {
        CloseHandle(connect_event);
        ProEngineerDisconnect(&process, 15);
        return 22;
    }

    const DWORD pid = GetCurrentProcessId();
    const unsigned long long started_tick = GetTickCount64();
    write_daemon_state(state_file, {{"pid", pid},
                                    {"pipe_name", utf8(pipe_name)},
                                    {"connect_id", connect_id},
                                    {"session_fingerprint", session_fp},
                                    {"idle_seconds", idle_seconds},
                                    {"started_tick_ms", started_tick},
                                    {"exe_path", utf8(exe_buf)},
                                    {"status", "ready"}});

    bool running = true;
    while (running) {
        ResetEvent(connect_event);
        OVERLAPPED ov = {};
        ov.hEvent = connect_event;
        BOOL connected_now = ConnectNamedPipe(pipe, &ov);
        if (!connected_now) {
            DWORD err = GetLastError();
            if (err == ERROR_IO_PENDING) {
                DWORD wait_ms = idle_seconds * 1000U;
                DWORD wait_res = WaitForSingleObject(connect_event, wait_ms);
                if (wait_res == WAIT_TIMEOUT) {
                    CancelIoEx(pipe, &ov);
                    break;
                }
                if (wait_res != WAIT_OBJECT_0) {
                    CancelIoEx(pipe, &ov);
                    break;
                }
                DWORD transferred = 0;
                if (!GetOverlappedResult(pipe, &ov, &transferred, FALSE)) {
                    DisconnectNamedPipe(pipe);
                    continue;
                }
            } else if (err != ERROR_PIPE_CONNECTED) {
                break;
            }
        }

        std::string line;
        if (read_pipe_line(pipe, line)) {
            try {
                J req = J::parse(line);
                std::string cmd = req.value("cmd", "");
                if (cmd == "ping") {
                    std::string live_id;
                    if (session_still_alive(live_id)) {
                        write_pipe_json(pipe, {{"ok", true},
                                               {"pid", pid},
                                               {"connect_id", live_id},
                                               {"session_fingerprint", session_fp}});
                    } else {
                        write_pipe_json(pipe, {{"ok", false}, {"reason", "session_disconnected"}});
                        running = false;
                    }
                } else if (cmd == "shutdown") {
                    write_pipe_json(pipe, {{"ok", true}, {"stopping", true}});
                    running = false;
                } else if (cmd == "generic") {
                    std::string job_dir_utf8 = req.value("job_dir", "");
                    std::wstring job_dir = wide(job_dir_utf8);
                    std::string model_type = "part";
                    try {
                        std::ifstream rf(job_dir + L"\\request.json");
                        J rj;
                        rf >> rj;
                        model_type = rj["model"].value("model_type", "part");
                    } catch (...) {
                    }
                    if (model_type == "drawing") {
                        write_pipe_json(pipe, {{"ok", false},
                                               {"fallback_cold", true},
                                               {"reason", "drawing_uses_cold_worker"}});
                    } else {
                        std::string live_id;
                        if (!session_still_alive(live_id)) {
                            write_pipe_json(pipe, {{"ok", false},
                                                   {"fallback_cold", true},
                                                   {"reason", "session_disconnected"}});
                            running = false;
                        } else {
                            int rc = run_generic_with_session(job_dir, &process);
                            write_pipe_json(pipe, {{"ok", true}, {"returncode", rc}});
                            // If session died mid-job, retire daemon so next job reconnects
                            // cleanly.
                            if (!session_still_alive(live_id))
                                running = false;
                        }
                    }
                } else {
                    write_pipe_json(pipe, {{"ok", false}, {"reason", "unknown_command"}});
                }
            } catch (const std::exception &exc) {
                write_pipe_json(pipe, {{"ok", false}, {"reason", exc.what()}});
            }
        }
        DisconnectNamedPipe(pipe);
    }

    CloseHandle(pipe);
    CloseHandle(connect_event);
    remove_daemon_state(state_file);
    ProEngineerDisconnect(&process, 15);
    return 0;
}
