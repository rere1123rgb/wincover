// wcinject.exe <pid> <hwnd> <affinity>
// 창가리기의 '캡처에서만 가리기' 도우미. 대상 프로세스에 wcaff.dll 을 올려 그 창의
// 캡처 제외 설정(SetWindowDisplayAffinity)을 바꾼다. 같은 비트(32/64)용으로 따로 빌드한다.
// 종료 코드: 0 성공, 2 인자, 3 프로세스 열기 실패(권한), 4 DLL 없음, 5 올리기 실패, 6 바뀌지 않음
// 같은 프로세스에 대한 일은 이름 있는 뮤텍스로 하나씩만 한다(겹치면 DLL 이 한 번만 올라가 일이 사라진다).
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <sddl.h>
#include <tlhelp32.h>
#include <stdlib.h>

typedef struct {
    DWORD affinity, count, done, attached, finished, pad;
    unsigned long long hwnds[64];
} AffJob;

#ifdef _WIN64
#define DLL_NAME L"wcaff64.dll"
#else
#define DLL_NAME L"wcaff32.dll"
#endif

// 대상 프로세스 안에서 DLL 이 올라간 주소
static BYTE *remote_module_base(DWORD pid) {
    BYTE *base = NULL;
    for (int tries = 0; tries < 5 && !base; tries++) {
        HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid);
        if (snap == INVALID_HANDLE_VALUE) {
            if (GetLastError() == ERROR_BAD_LENGTH) continue;
            break;
        }
        MODULEENTRY32W me;
        me.dwSize = sizeof(me);
        if (Module32FirstW(snap, &me)) {
            do {
                if (lstrcmpiW(me.szModule, DLL_NAME) == 0) { base = me.modBaseAddr; break; }
            } while (Module32NextW(snap, &me));
        }
        CloseHandle(snap);
    }
    return base;
}

static int run(DWORD pid, unsigned long long hwnd, DWORD aff, const wchar_t *dll,
               SECURITY_ATTRIBUTES *sa) {
    HANDLE hp = OpenProcess(PROCESS_CREATE_THREAD | PROCESS_VM_OPERATION | PROCESS_VM_WRITE |
                            PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, FALSE, pid);
    if (!hp) return 3;

    wchar_t name[64];
    wsprintfW(name, L"Local\\WinCoverAff_%lu", pid);
    HANDLE map = CreateFileMappingW(INVALID_HANDLE_VALUE, sa, PAGE_READWRITE, 0, sizeof(AffJob), name);
    AffJob *job = map ? (AffJob *)MapViewOfFile(map, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(AffJob)) : NULL;
    if (!job) { if (map) CloseHandle(map); CloseHandle(hp); return 5; }
    ZeroMemory(job, sizeof(*job));
    job->affinity = aff;
    job->count = 1;
    job->hwnds[0] = hwnd;

    int rc = 5;
    int leak_remote = 0;
    SIZE_T size = (lstrlenW(dll) + 1) * sizeof(wchar_t);
    void *remote = VirtualAllocEx(hp, NULL, size, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (remote && WriteProcessMemory(hp, remote, dll, size, NULL)) {
        LPTHREAD_START_ROUTINE load = (LPTHREAD_START_ROUTINE)GetProcAddress(
            GetModuleHandleW(L"kernel32.dll"), "LoadLibraryW");
        HANDLE th = CreateRemoteThread(hp, NULL, 0, load, remote, 0, NULL);
        if (th) {
            DWORD w = WaitForSingleObject(th, 3000);
            if (w != WAIT_OBJECT_0) {
                leak_remote = 1;      // 스레드가 아직 문자열을 읽을 수 있으니 해제하지 않는다
            } else {
                DWORD loaded = 0;
                GetExitCodeThread(th, &loaded);
                int ran = 1;
                if (loaded == 0) {
                    ran = 0;          // 올리지 못함
                } else if (!job->attached) {
                    // 이미 올라가 있던 DLL: DllMain 이 안 불렸으니 내보낸 함수를 직접 부른다.
                    // (방금 LoadLibrary 로 얻은 참조는 그 스레드가 풀어 준다)
                    ran = 0;
                    HMODULE lm = LoadLibraryExW(dll, NULL, DONT_RESOLVE_DLL_REFERENCES);
                    FARPROC fn = lm ? GetProcAddress(lm, "WcRun") : NULL;
                    BYTE *rbase = remote_module_base(pid);
                    if (fn && rbase) {
                        LPTHREAD_START_ROUTINE rf = (LPTHREAD_START_ROUTINE)(rbase + ((BYTE *)fn - (BYTE *)lm));
                        HANDLE t2 = CreateRemoteThread(hp, NULL, 0, rf, NULL, 0, NULL);
                        if (t2) { WaitForSingleObject(t2, 3000); CloseHandle(t2); ran = 1; }
                    }
                    if (lm) FreeLibrary(lm);
                }
                if (ran) {
                    for (int i = 0; i < 300 && !job->finished; i++) Sleep(10);
                    DWORD cur = 0xFFFFFFFF;
                    for (int i = 0; i < 150; i++) {
                        if (GetWindowDisplayAffinity((HWND)(ULONG_PTR)hwnd, &cur) && cur == aff) break;
                        Sleep(20);
                    }
                    rc = (cur == aff) ? 0 : 6;
                    // 다음 일이 새로 올라올 수 있게, 일꾼이 내려갈 때까지 잠깐 기다린다
                    for (int i = 0; i < 50 && remote_module_base(pid); i++) Sleep(20);
                }
            }
            CloseHandle(th);
        }
    }
    if (remote && !leak_remote) VirtualFreeEx(hp, remote, 0, MEM_RELEASE);
    UnmapViewOfFile(job);
    CloseHandle(map);
    CloseHandle(hp);
    return rc;
}

int wmain(int argc, wchar_t **argv) {
    if (argc < 4) return 2;
    DWORD pid = (DWORD)wcstoul(argv[1], NULL, 10);
    unsigned long long hwnd = _wcstoui64(argv[2], NULL, 10);
    DWORD aff = (DWORD)wcstoul(argv[3], NULL, 0);

    wchar_t dll[MAX_PATH];
    GetModuleFileNameW(NULL, dll, MAX_PATH);
    wchar_t *slash = wcsrchr(dll, L'\\');
    if (!slash) return 4;
    lstrcpyW(slash + 1, DLL_NAME);
    if (GetFileAttributesW(dll) == INVALID_FILE_ATTRIBUTES) return 4;

    // 관리자 권한 도우미 <-> 일반 권한 대상, AppContainer 대상도 열 수 있게 모두 허용 + 낮은 무결성
    SECURITY_ATTRIBUTES sa;
    sa.nLength = sizeof(sa);
    sa.bInheritHandle = FALSE;
    sa.lpSecurityDescriptor = NULL;
    ConvertStringSecurityDescriptorToSecurityDescriptorW(
        L"D:(A;;GA;;;WD)(A;;GA;;;AC)S:(ML;;NW;;;LW)", SDDL_REVISION_1, &sa.lpSecurityDescriptor, NULL);

    wchar_t mname[64];
    wsprintfW(mname, L"Local\\WinCoverInj_%lu", pid);
    HANDLE mtx = CreateMutexW(&sa, FALSE, mname);
    if (!mtx) return 5;
    DWORD w = WaitForSingleObject(mtx, 5000);
    if (w != WAIT_OBJECT_0 && w != WAIT_ABANDONED) { CloseHandle(mtx); return 5; }
    int rc = run(pid, hwnd, aff, dll, &sa);
    ReleaseMutex(mtx);
    CloseHandle(mtx);
    if (sa.lpSecurityDescriptor) LocalFree(sa.lpSecurityDescriptor);
    return rc;
}
