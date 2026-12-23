// wcaff.dll: 이 DLL이 올라간 프로세스의 창에 '캡처에서 빼기'(WDA_EXCLUDEFROMCAPTURE)를 켜거나 끈다.
// Windows는 SetWindowDisplayAffinity 를 창을 가진 프로세스 안에서만 허용하므로,
// 창가리기 도우미가 이 DLL을 대상 프로세스에 올려서 그 안에서 부르게 한다.
// 할 일은 이름 있는 공유 메모리 "Local\WinCoverAff_<pid>" 에서 읽는다.
// 첫 적재 때는 DllMain 이 일꾼(WcRun)을 띄운다. 이미 올라가 있던 경우(DllMain 이 안 불림)에는
// 도우미가 내보낸 함수 WcRun 을 원격 스레드로 직접 부른다. 일꾼은 일을 마치면(finished=1)
// 자기 몫의 참조를 풀고 내려간다. 도우미가 프로세스별 뮤텍스로 일이 겹치지 않게 한다.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

typedef struct {
    DWORD affinity;      // 0x11 = 캡처에서 빼기, 0 = 되돌리기
    DWORD count;         // 0 이면 이 프로세스의 보이는 최상위 창 전부
    DWORD done;          // 처리한 창 수(결과)
    DWORD attached;      // DllMain 이 첫 적재 때 1로 표시(일꾼이 따로 온다는 뜻)
    DWORD finished;      // 일꾼이 일을 마치면 1
    DWORD pad;
    unsigned long long hwnds[64];
} AffJob;

static HMODULE g_self;

typedef struct { AffJob *job; DWORD pid; } EnumCtx;

static BOOL CALLBACK each_window(HWND h, LPARAM lp) {
    EnumCtx *c = (EnumCtx *)lp;
    DWORD pid = 0;
    GetWindowThreadProcessId(h, &pid);
    if (pid == c->pid && IsWindowVisible(h)) {
        if (SetWindowDisplayAffinity(h, c->job->affinity)) c->job->done++;
    }
    return TRUE;
}

#ifndef _WIN64
#pragma comment(linker, "/EXPORT:WcRun=_WcRun@4")
#endif

__declspec(dllexport) DWORD WINAPI WcRun(LPVOID unused) {
    wchar_t name[64];
    DWORD pid = GetCurrentProcessId();
    wsprintfW(name, L"Local\\WinCoverAff_%lu", pid);
    HANDLE map = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, name);
    if (map) {
        AffJob *job = (AffJob *)MapViewOfFile(map, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(AffJob));
        if (job) {
            job->done = 0;
            if (job->count == 0) {
                EnumCtx c = { job, pid };
                EnumWindows(each_window, (LPARAM)&c);
            } else {
                for (DWORD i = 0; i < job->count && i < 64; i++) {
                    HWND h = (HWND)(ULONG_PTR)job->hwnds[i];
                    DWORD owner = 0;
                    GetWindowThreadProcessId(h, &owner);
                    if (owner == pid && SetWindowDisplayAffinity(h, job->affinity)) job->done++;
                }
            }
            job->finished = 1;
            UnmapViewOfFile(job);
        }
        CloseHandle(map);
    }
    FreeLibraryAndExitThread(g_self, 0);
    return 0;
}

static void mark_attached(void) {
    wchar_t name[64];
    wsprintfW(name, L"Local\\WinCoverAff_%lu", GetCurrentProcessId());
    HANDLE map = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, name);
    if (!map) return;
    AffJob *job = (AffJob *)MapViewOfFile(map, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(AffJob));
    if (job) { job->attached = 1; UnmapViewOfFile(job); }
    CloseHandle(map);
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_self = inst;
        DisableThreadLibraryCalls(inst);
        mark_attached();
        HANDLE t = CreateThread(NULL, 0, WcRun, NULL, 0, NULL);
        if (t) CloseHandle(t);
    }
    return TRUE;
}
