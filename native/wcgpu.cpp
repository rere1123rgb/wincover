// wcgpu.cpp - GPU path for 창가리기 window covers.
// Windows.Graphics.Capture (target window) -> D3D11 shaders -> DirectComposition swapchain on the
// cover window (created by the engine with WS_EX_NOREDIRECTIONBITMAP). The spots can go to a second window that
// only the user sees (see wcg_view), so that the cover stays whole in captures.
// Plain C ABI for ctypes. 64-bit only. Every export catches all exceptions.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <unknwn.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <dcomp.h>
#include <d3dcompiler.h>
#include <winrt/base.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Foundation.Metadata.h>
#include <winrt/Windows.Graphics.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>
#include <atomic>
#include <memory>
#include <mutex>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <set>
#include <thread>

#pragma comment(lib, "d3d11.lib")
#pragma comment(lib, "dxgi.lib")
#pragma comment(lib, "dcomp.lib")
#pragma comment(lib, "d3dcompiler.lib")
#pragma comment(lib, "windowsapp.lib")
#pragma comment(lib, "user32.lib")

namespace wgc = winrt::Windows::Graphics::Capture;
namespace wdx = winrt::Windows::Graphics::DirectX;
namespace wd3d = winrt::Windows::Graphics::DirectX::Direct3D11;

// Must match wincover/gpu.py WcgParams.
struct WcgParams {
    int mode;            // 0 blur, 1 mosaic, 2 near, 3 picture (see wcg_picture; target only in the spots)
    int cover_w, cover_h;
    int sw, sh;          // downsampled size
    int gauss;           // 1 = 5x5 gaussian (sigma 1) at the small size
    int gray;
    int two_tone;
    float gain;          // near: high-pass gain
    float dim;           // near: black overlay alpha 0..0.9
    float opacity;       // 0..1 (setting x fade)
    int crop_x, crop_y;  // cover origin relative to GetWindowRect origin of the target
    int frame_dx, frame_dy;  // DWM extended frame origin relative to GetWindowRect origin
    int frame_w, frame_h;    // DWM extended frame size
    int nspots;
    float spot_x[4], spot_y[4];  // cover-local pixels
    float spot_rx, spot_ry, spot_peak;
    int view;            // 1 = draw the spots in the view window only (see wcg_view), never in the cover
};

struct alignas(16) CB {
    float srcSize[2], dstSize[2];   // down: src(crop) -> small ; final: small, cover
    float coverSize[2], cropSize[2];
    int mode, gray, two_tone, nspots;
    float gain, dim, opacity, pad0;
    float spot_rx, spot_ry, spot_peak, pad1;
    float spots[4][4];              // xy used
    int org[2], pad2[2];            // where the crop starts inside the target's picture
};

static const char* kHlsl = R"HLSL(
cbuffer P : register(b0) {
    float2 srcSize; float2 dstSize;
    float2 coverSize; float2 cropSize;
    int mode; int gray; int two_tone; int nspots;
    float gain; float dim; float opacity; float pad0;
    float spot_rx; float spot_ry; float spot_peak; float pad1;
    float4 spots[4];
    int2 org; int2 pad2;
};
Texture2D<float4> T0 : register(t0);
Texture2D<float4> T1 : register(t1);
SamplerState LIN : register(s0);
SamplerState PNT : register(s1);

float4 VS(uint id : SV_VertexID) : SV_Position {
    float2 uv = float2((id << 1) & 2, id & 2);
    return float4(uv * float2(2, -2) + float2(-1, 1), 0, 1);
}
float luma(float3 c) { return dot(c, float3(0.299, 0.587, 0.114)); }

// Box downscale with exact fractional coverage (same as PIL Image.BOX).
float4 PS_Down(float4 pos : SV_Position) : SV_Target {
    float2 sc = srcSize / dstSize;
    float2 o = floor(pos.xy);
    float2 a = o * sc, b = (o + 1) * sc;
    int x0 = (int)floor(a.x), x1 = (int)ceil(b.x);
    int y0 = (int)floor(a.y), y1 = (int)ceil(b.y);
    int2 mx = int2(srcSize) - 1;
    float3 acc = 0; float wsum = 0;
    [loop] for (int y = y0; y < y1; y++) {
        float wy = min(b.y, y + 1) - max(a.y, y);
        [loop] for (int x = x0; x < x1; x++) {
            float wx = min(b.x, x + 1) - max(a.x, x);
            float w = wx * wy;
            acc += T0.Load(int3(clamp(int2(x, y), 0, mx) + org, 0)).rgb * w;
            wsum += w;
        }
    }
    float3 c = acc / max(wsum, 1e-6);
    if (gray) c = luma(c);
    return float4(c, 1);
}

// 5x5 gaussian sigma 1 at the small size (PIL GaussianBlur(1) look-alike).
float4 PS_Gauss(float4 pos : SV_Position) : SV_Target {
    static const float k[5] = {0.0545, 0.2442, 0.4026, 0.2442, 0.0545};
    int2 p = int2(pos.xy); int2 mx = int2(dstSize) - 1;
    float3 acc = 0;
    [unroll] for (int j = -2; j <= 2; j++)
        [unroll] for (int i = -2; i <= 2; i++)
            acc += T0.Load(int3(clamp(p + int2(i, j), 0, mx), 0)).rgb * (k[i + 2] * k[j + 2]);
    return float4(acc, 1);
}

float spotw(float d) {
    if (d >= 1) return 0;
    if (d < 0.35) return lerp(1.0, 0.8, d / 0.35);
    if (d < 0.7) return lerp(0.8, 0.3, (d - 0.35) / 0.35);
    return lerp(0.3, 0.0, (d - 0.7) / 0.3);
}

float4 PS_Final(float4 pos : SV_Position) : SV_Target {
    float2 uv = pos.xy / coverSize;
    float3 c = (mode == 1) ? T0.SampleLevel(PNT, uv, 0).rgb : T0.SampleLevel(LIN, uv, 0).rgb;
    bool needSrc = (mode == 2) || (nspots > 0);
    float3 s = 0;
    if (needSrc) {
        int2 sp = clamp(int2(floor(pos.xy * cropSize / coverSize)), 0, int2(cropSize) - 1);
        s = T1.Load(int3(sp + org, 0)).rgb;
        if (gray) s = luma(s);
    }
    if (mode == 2) c = saturate((s - c) * gain + 128.0 / 255.0);
    for (int i = 0; i < nspots; i++) {
        float2 d = (pos.xy - spots[i].xy) / float2(spot_rx, spot_ry);
        float a = spot_peak * spotw(length(d));
        c = lerp(c, s, a);
    }
    if (two_tone) c = lerp(float3(52, 57, 64), float3(98, 106, 118), luma(c)) / 255.0;
    if (mode == 2) c *= (1.0 - dim);
    return float4(c * opacity, opacity);
}

// The spots alone. Blended over a cover without spots this gives the same picture as PS_Final with them.
float4 PS_Spots(float4 pos : SV_Position) : SV_Target {
    float keep = 1;
    for (int i = 0; i < nspots; i++)
        keep *= 1 - spot_peak * spotw(length((pos.xy - spots[i].xy) / float2(spot_rx, spot_ry)));
    int2 sp = clamp(int2(floor(pos.xy * cropSize / coverSize)), 0, int2(cropSize) - 1);
    float3 raw = T1.Load(int3(sp + org, 0)).rgb, s = raw;
    if (gray) s = luma(s);
    if (two_tone) s = lerp(float3(52, 57, 64), float3(98, 106, 118), luma(s)) / 255.0;
    if (mode == 2) s *= (1.0 - dim);
    return float4(lerp(raw, s, opacity), 1) * (1 - keep);   // the target itself is what a see-through cover lets through
}
)HLSL";

using winrt::com_ptr;

static std::recursive_mutex g_lock;          // guards the immediate context and DComp device
static com_ptr<ID3D11Device> g_dev;
static com_ptr<ID3D11DeviceContext> g_ctx;
static com_ptr<IDXGIFactory2> g_factory;
static com_ptr<IDCompositionDevice> g_dcomp;
static wd3d::IDirect3DDevice g_rtdev{nullptr};
static com_ptr<ID3D11VertexShader> g_vs;
static com_ptr<ID3D11PixelShader> g_psDown, g_psGauss, g_psFinal, g_psSpots;
static com_ptr<ID3D11SamplerState> g_lin, g_pnt;
static com_ptr<ID3D11Buffer> g_cb;
static std::atomic<int> g_dev_lost{0};
static std::mutex g_closing_lock;
static std::multiset<ULONGLONG> g_closing;   // when each background capture teardown still running is due (tick)
static HANDLE g_quitting = CreateEventW(nullptr, TRUE, FALSE, nullptr);   // set = do not wait before closing
static int g_inited = 0;
static wchar_t g_err[512] = L"";

// Debug trace (only when the WCGPU_TRACE environment variable is set): %TEMP%\\wcgpu_trace.txt
static void trace(const char* m) {
    static int on = -1;
    if (on < 0) on = GetEnvironmentVariableA("WCGPU_TRACE", nullptr, 0) > 0;
    if (!on) return;
    char path[MAX_PATH + 32] = "";
    DWORD n = GetTempPathA(MAX_PATH, path);
    if (!n || n > MAX_PATH) return;
    strcat_s(path, "wcgpu_trace.txt");
    FILE* f = nullptr;
    if (fopen_s(&f, path, "a") == 0 && f) {
        fprintf(f, "%lu %lu %s\n", GetTickCount(), GetCurrentThreadId(), m); fclose(f);
    }
}

static void set_err(const wchar_t* msg, HRESULT hr = 0) {
    swprintf_s(g_err, L"%s (0x%08X)", msg, (unsigned)hr);
}

struct Tex {
    com_ptr<ID3D11Texture2D> t;
    com_ptr<ID3D11ShaderResourceView> srv;
    com_ptr<ID3D11RenderTargetView> rtv;
    int w = 0, h = 0;
    bool ensure(int W, int H, bool rt) {
        if (t && w == W && h == H) return true;
        t = nullptr; srv = nullptr; rtv = nullptr; w = h = 0;
        D3D11_TEXTURE2D_DESC d{};
        d.Width = W; d.Height = H; d.MipLevels = 1; d.ArraySize = 1;
        d.Format = DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count = 1;
        d.Usage = D3D11_USAGE_DEFAULT;
        d.BindFlags = D3D11_BIND_SHADER_RESOURCE | (rt ? D3D11_BIND_RENDER_TARGET : 0);
        if (FAILED(g_dev->CreateTexture2D(&d, nullptr, t.put()))) return false;
        if (FAILED(g_dev->CreateShaderResourceView(t.get(), nullptr, srv.put()))) return false;
        if (rt && FAILED(g_dev->CreateRenderTargetView(t.get(), nullptr, rtv.put()))) return false;
        w = W; h = H;
        return true;
    }
};

// Windows 10 always draws a yellow border around a captured window.
static bool can_hide_border() {
    return winrt::Windows::Foundation::Metadata::ApiInformation::IsPropertyPresent(
        L"Windows.Graphics.Capture.GraphicsCaptureSession", L"IsBorderRequired");
}

// One of our windows with a composition swapchain on it. Requires g_lock.
struct Out {
    HWND hwnd = nullptr;
    com_ptr<IDXGISwapChain1> sc;
    com_ptr<IDCompositionTarget> dtarget;
    com_ptr<IDCompositionVisual> visual;
    int w = 0, h = 0;

    bool ensure(int W, int H) {
        if (W < 1 || H < 1) return false;
        if (sc && w == W && h == H) return true;
        if (sc) {
            g_ctx->OMSetRenderTargets(0, nullptr, nullptr);
            HRESULT hr = sc->ResizeBuffers(2, W, H, DXGI_FORMAT_B8G8R8A8_UNORM, 0);
            if (FAILED(hr)) { set_err(L"ResizeBuffers", hr); return false; }
        } else {
            DXGI_SWAP_CHAIN_DESC1 d{};
            d.Width = W; d.Height = H; d.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
            d.SampleDesc.Count = 1; d.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
            d.BufferCount = 2; d.SwapEffect = DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL;
            d.AlphaMode = DXGI_ALPHA_MODE_PREMULTIPLIED; d.Scaling = DXGI_SCALING_STRETCH;
            HRESULT hr = g_factory->CreateSwapChainForComposition(g_dev.get(), &d, nullptr, sc.put());
            if (FAILED(hr)) { set_err(L"CreateSwapChainForComposition", hr); return false; }
            hr = g_dcomp->CreateTargetForHwnd(hwnd, TRUE, dtarget.put());
            if (FAILED(hr)) { set_err(L"CreateTargetForHwnd", hr); return false; }
            hr = g_dcomp->CreateVisual(visual.put());
            if (FAILED(hr)) { set_err(L"CreateVisual", hr); return false; }
            visual->SetContent(sc.get());
            dtarget->SetRoot(visual.get());
            hr = g_dcomp->Commit();
            if (FAILED(hr)) { set_err(L"Commit", hr); return false; }
        }
        w = W; h = H;
        return true;
    }

    com_ptr<ID3D11RenderTargetView> rtv() {
        com_ptr<ID3D11Texture2D> bb;
        com_ptr<ID3D11RenderTargetView> v;
        if (SUCCEEDED(sc->GetBuffer(0, IID_PPV_ARGS(bb.put())))) g_dev->CreateRenderTargetView(bb.get(), nullptr, v.put());
        return v;
    }

    int present() {     // 0 or the error for Cover::error
        HRESULT hr = sc->Present(0, 0);
        if (hr == DXGI_ERROR_DEVICE_REMOVED || hr == DXGI_ERROR_DEVICE_RESET) {
            g_dev_lost = 1; set_err(L"device lost", hr); return -2;
        }
        if (FAILED(hr)) { set_err(L"Present", hr); return -3; }
        return 0;
    }

    void drop() {
        if (dtarget) { dtarget->SetRoot(nullptr); g_dcomp->Commit(); }
        visual = nullptr; dtarget = nullptr; sc = nullptr; w = h = 0;
    }
};

struct Cover : std::enable_shared_from_this<Cover> {
    HWND target = nullptr;
    WcgParams p{};
    bool have_params = false;
    Out out, view;                   // the cover, and the window for the spots alone (hwnd null = none)
    wgc::GraphicsCaptureItem item{nullptr};
    wgc::Direct3D11CaptureFramePool pool{nullptr};
    wgc::GraphicsCaptureSession session{nullptr};
    winrt::event_token tok_frame{}, tok_closed{};
    winrt::Windows::Graphics::SizeInt32 pool_size{0, 0};
    Tex src, small1, small2, pic;
    int src_w = 0, src_h = 0;        // size of the target's last whole picture, at the top left of src
    bool have_src = false;
    ULONGLONG cut_since = 0;         // a frame did not fit the pool and no whole one has come since (tick, 0 = no)
    std::atomic<int> frames{0};      // renders that used real content
    std::atomic<int> error{0};       // <0 error
    std::atomic<int> last_w{0}, last_h{0};   // size of the last real render
    bool closed = false;

    bool present(Out& o) {
        int e = o.present();
        if (e) error = e;
        return e == 0;
    }

    // Fill with opaque mid gray (when there is no content yet: never let the target show through).
    void fill_gray() {
        auto rtv = out.rtv();
        if (!rtv) return;
        float c[4] = {0.5f, 0.5f, 0.5f, 1.0f};
        g_ctx->ClearRenderTargetView(rtv.get(), c);
        present(out);
    }

    void draw(ID3D11RenderTargetView* rtv, int W, int H, ID3D11PixelShader* ps,
              ID3D11ShaderResourceView* t0, ID3D11ShaderResourceView* t1, const CB& cb) {
        g_ctx->UpdateSubresource(g_cb.get(), 0, nullptr, &cb, 0, 0);
        D3D11_VIEWPORT vp{0, 0, (float)W, (float)H, 0, 1};
        g_ctx->RSSetViewports(1, &vp);
        g_ctx->OMSetRenderTargets(1, &rtv, nullptr);
        ID3D11ShaderResourceView* srvs[2] = {t0, t1};
        g_ctx->PSSetShaderResources(0, 2, srvs);
        g_ctx->PSSetShader(ps, nullptr, 0);
        g_ctx->Draw(3, 0);
        ID3D11ShaderResourceView* none[2] = {nullptr, nullptr};
        g_ctx->PSSetShaderResources(0, 2, none);
        g_ctx->OMSetRenderTargets(0, nullptr, nullptr);
    }

    // Requires g_lock. Constants and pipeline state shared by all draws.
    CB begin() {
        CB cb{};
        cb.coverSize[0] = (float)p.cover_w; cb.coverSize[1] = (float)p.cover_h;
        int cx = 0, cy = 0, cw = 1, ch = 1;
        if (have_src) crop(cx, cy, cw, ch);
        cb.org[0] = cx; cb.org[1] = cy;
        cb.cropSize[0] = (float)cw; cb.cropSize[1] = (float)ch;
        cb.mode = p.mode; cb.gray = p.gray; cb.two_tone = p.two_tone;
        cb.nspots = have_src ? std::clamp(p.nspots, 0, 4) : 0;   // a picture is shown before the target's first frame
        cb.srcSize[0] = (float)cw; cb.srcSize[1] = (float)ch;
        cb.gain = p.gain; cb.dim = p.dim; cb.opacity = std::clamp(p.opacity, 0.0f, 1.0f);
        cb.spot_rx = std::max(1.0f, p.spot_rx); cb.spot_ry = std::max(1.0f, p.spot_ry);
        cb.spot_peak = p.spot_peak;
        for (int i = 0; i < 4; i++) { cb.spots[i][0] = p.spot_x[i]; cb.spots[i][1] = p.spot_y[i]; }
        g_ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        g_ctx->IASetInputLayout(nullptr);
        g_ctx->VSSetShader(g_vs.get(), nullptr, 0);
        ID3D11Buffer* cbs[1] = {g_cb.get()};
        g_ctx->PSSetConstantBuffers(0, 1, cbs);
        ID3D11SamplerState* ss[2] = {g_lin.get(), g_pnt.get()};
        g_ctx->PSSetSamplers(0, 2, ss);
        return cb;
    }

    // Requires g_lock. Renders the cached source with current params and presents (the spots in the view window too).
    void render() {
        if (closed || g_dev_lost || !have_params) return;
        int W = p.cover_w, H = p.cover_h;
        if (!out.ensure(W, H)) { error = -3; return; }
        const bool picture = p.mode == 3;
        if (picture ? !pic.t : !have_src) { fill_gray(); return; }
        int sw = std::max(1, p.sw), sh = std::max(1, p.sh);
        if (!picture && (!small1.ensure(sw, sh, true) || !small2.ensure(sw, sh, true))) { error = -3; return; }
        CB cb = begin();
        if (p.view) cb.nspots = 0;
        // 1) box downscale (+gray)
        cb.dstSize[0] = (float)sw; cb.dstSize[1] = (float)sh;
        if (!picture) draw(small1.rtv.get(), sw, sh, g_psDown.get(), src.srv.get(), nullptr, cb);
        Tex* low = picture ? &pic : &small1;
        // 2) gaussian at small size
        if (p.gauss && p.mode == 0) {
            draw(small2.rtv.get(), sw, sh, g_psGauss.get(), small1.srv.get(), nullptr, cb);
            low = &small2;
        }
        // 3) upscale + near + spots + two-tone + dim + opacity
        auto rtv = out.rtv();
        if (!rtv) { error = -3; return; }
        draw(rtv.get(), W, H, g_psFinal.get(), low->srv.get(), src.srv.get(), cb);
        if (present(out)) {
            last_w = W; last_h = H;
            frames++;
        }
        render_view();
    }

    // Requires g_lock. The spots in their own window. The caller hides that window while there are none.
    void render_view() {
        if (closed || g_dev_lost || !have_params || !p.view || !view.hwnd || p.nspots < 1) return;
        if (!view.ensure(p.cover_w, p.cover_h)) { error = -3; return; }
        auto rtv = view.rtv();
        if (!rtv) { error = -3; return; }
        CB cb = begin();
        draw(rtv.get(), p.cover_w, p.cover_h, g_psSpots.get(), nullptr, src.srv.get(), cb);
        present(view);
    }

    // Part of the target's picture that lies under the cover. The picture may be a moment older or newer than
    // the parameters (window being resized): then what both have is stretched over the whole cover instead of
    // showing black at the right and bottom.
    void crop(int& x, int& y, int& w, int& h) const {
        int ox = p.crop_x, oy = p.crop_y;
        // Window capture content is either the GetWindowRect area or the DWM frame area.
        if (std::abs(src_w - p.frame_w) <= 1 && std::abs(src_h - p.frame_h) <= 1) {
            ox -= p.frame_dx; oy -= p.frame_dy;
        }
        int x0 = std::max(0, ox), y0 = std::max(0, oy);
        int x1 = std::min(src_w, ox + p.cover_w), y1 = std::min(src_h, oy + p.cover_h);
        if (x1 - x0 < 1 || y1 - y0 < 1) { x0 = y0 = 0; x1 = src_w; y1 = src_h; }
        x = x0; y = y0; w = x1 - x0; h = y1 - y0;
    }

    // Requires g_lock. Keep the whole picture, not only the part under the cover: a window that does not change
    // sends no other frame, and the parameters for its new size may come after its last one.
    void take_frame(ID3D11Texture2D* tex, int cw, int ch) {
        if (cw < 1 || ch < 1) return;
        if (!src.ensure(pool_size.Width, pool_size.Height, false)) { error = -3; return; }
        D3D11_BOX box{0, 0, 0, (UINT)cw, (UINT)ch, 1};
        g_ctx->CopySubresourceRegion(src.t.get(), 0, 0, 0, 0, tex, 0, &box);
        src_w = cw; src_h = ch;
        have_src = true;
    }

    void on_frame() {
        // Whole handler under the lock: close() flips `closed` under the same lock, so the pool and
        // swapchain are never used after (or during) teardown. TryGetNextFrame/Recreate don't block.
        std::lock_guard<std::recursive_mutex> lk(g_lock);
        if (closed || !pool) return;
        trace("frame: in");
        auto f = pool.TryGetNextFrame();
        if (!f) return;
        auto cs = f.ContentSize();
        try {
            auto access = f.Surface().as<::Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess>();
            com_ptr<ID3D11Texture2D> tex;
            winrt::check_hresult(access->GetInterface(IID_PPV_ARGS(tex.put())));
            take_frame(tex.get(), std::min(cs.Width, pool_size.Width), std::min(cs.Height, pool_size.Height));
            if (p.mode != 3 || (p.nspots > 0 && !p.view)) render();
            else render_view();     // a picture does not show the target, the spots do
        } catch (...) {
            error = -4;
        }
        trace("frame: rendered");
        f.Close();
        // The pool only ever grows. A window coming back from the taskbar first sends a picture of its minimized
        // size; shrinking the pool for that would cut off the next, real one, and a still window sends no other.
        if (cs.Width > pool_size.Width || cs.Height > pool_size.Height) {
            auto grow = [](int now, int want) { return want > now ? std::min(16384, want + want / 4) : now; };   // room for a window being dragged larger
            pool_size = {grow(pool_size.Width, cs.Width), grow(pool_size.Height, cs.Height)};
            pool.Recreate(g_rtdev, wdx::DirectXPixelFormat::B8G8R8A8UIntNormalized, 2, pool_size);
            if (!cut_since) cut_since = GetTickCount64();
        } else {
            cut_since = 0;
        }
    }

    // Frame pool and session for `item`. Needs the item to be set; replaces the running ones (see restart).
    bool start(bool allow_border) {
        auto pl = wgc::Direct3D11CaptureFramePool::CreateFreeThreaded(
            g_rtdev, wdx::DirectXPixelFormat::B8G8R8A8UIntNormalized, 2, pool_size);
        auto ss = pl.CreateCaptureSession(item);
        using winrt::Windows::Foundation::Metadata::ApiInformation;
        const wchar_t* cls = L"Windows.Graphics.Capture.GraphicsCaptureSession";
        if (ApiInformation::IsPropertyPresent(cls, L"IsCursorCaptureEnabled")) ss.IsCursorCaptureEnabled(false);
        bool border_off = false;
        if (can_hide_border()) {
            static std::atomic<bool> asked{false};
            try {
                // Unpackaged apps are granted borderless access implicitly; ask anyway (no UI).
                if (!asked.exchange(true) && ApiInformation::IsTypePresent(L"Windows.Graphics.Capture.GraphicsCaptureAccess"))
                    wgc::GraphicsCaptureAccess::RequestAccessAsync(wgc::GraphicsCaptureAccessKind::Borderless).get();
            } catch (...) {}
            try { ss.IsBorderRequired(false); border_off = true; } catch (...) {}
        }
        if (!border_off && !allow_border) {
            set_err(L"capture border cannot be disabled");
            pl.Close();
            return false;
        }
        std::weak_ptr<Cover> wk = weak_from_this();
        auto tok = pl.FrameArrived([wk](auto&&, auto&&) {
            if (auto s = wk.lock()) {
                try { s->on_frame(); } catch (...) { s->error = -4; }
            }
        });
        std::lock_guard<std::recursive_mutex> lk(g_lock);
        pool = pl; session = ss; tok_frame = tok;
        return true;
    }

    // Stops a pool and session on a throwaway thread. GraphicsCaptureSession::Close() can block for a long time when
    // the target window is being destroyed (for example in a WinEvent callback on EVENT_OBJECT_DESTROY), and
    // the caller is the engine's UI thread.
    static void drop(wgc::GraphicsCaptureItem it, wgc::Direct3D11CaptureFramePool pl, wgc::GraphicsCaptureSession ss) {
        const ULONGLONG due = GetTickCount64() + 1000;
        auto done = [due] {
            std::lock_guard<std::mutex> lk(g_closing_lock);
            auto i = g_closing.find(due);
            if (i != g_closing.end()) g_closing.erase(i);
        };
        { std::lock_guard<std::mutex> lk(g_closing_lock); g_closing.insert(due); }
        try {
            std::thread([it, pl, ss, done]() mutable {
                CoInitializeEx(nullptr, COINIT_MULTITHREADED);
                // 대상 창이 막 닫힌 때 바로 닫으면 세션 닫기가 영영 안 끝나기도 한다: 1초 뒤에 닫는다(끝낼 때는 바로)
                WaitForSingleObject(g_quitting, 1000);
                trace("close: capture (bg)");
                try { if (pl) pl.Close(); } catch (...) {}
                try { if (ss) ss.Close(); } catch (...) {}
                ss = nullptr; pl = nullptr; it = nullptr;
                trace("close: capture closed (bg)");
                done();
            }).detach();
        } catch (...) { done(); }
    }

    // The last picture was cut off and the window has not sent a whole one: it is standing still, and Windows only
    // sends a picture when something changes - or when a capture starts. Engine thread only.
    void restart_if_cut() {
        wgc::Direct3D11CaptureFramePool pl{nullptr};
        wgc::GraphicsCaptureSession ss{nullptr};
        {
            std::lock_guard<std::recursive_mutex> lk(g_lock);
            if (closed || !cut_since || GetTickCount64() - cut_since < 120) return;
            cut_since = 0;
            pl = pool; ss = session;
        }
        trace("restart");
        try { if (pl) pl.FrameArrived(tok_frame); } catch (...) {}
        try {
            if (start(true)) session.StartCapture();
        } catch (...) { error = -4; }
        drop(nullptr, pl, ss);
    }

    void close() {
        wgc::GraphicsCaptureItem it{nullptr};
        wgc::Direct3D11CaptureFramePool pl{nullptr};
        wgc::GraphicsCaptureSession ss{nullptr};
        {
            std::lock_guard<std::recursive_mutex> lk(g_lock);
            if (closed) return;
            closed = true;          // a frame handler waiting on the lock will see this and return
            it = item; pl = pool; ss = session;
        }
        // Outside the lock: Close() may wait for an in-flight FrameArrived handler, which itself
        // waits for g_lock (deadlock if we held it here).
        trace("close: revoke");
        try { if (pl) pl.FrameArrived(tok_frame); } catch (...) {}
        try { if (it) it.Closed(tok_closed); } catch (...) {}
        drop(it, pl, ss);
        it = nullptr; pl = nullptr; ss = nullptr;
        trace("close: lock");
        std::lock_guard<std::recursive_mutex> lk(g_lock);
        trace("close: locked");
        session = nullptr; pool = nullptr; item = nullptr;
        view.drop(); out.drop();
        trace("close: committed");
        src = Tex(); small1 = Tex(); small2 = Tex(); pic = Tex();
        trace("close: done");
    }
};

struct Handle { std::shared_ptr<Cover> c; };

static void ensure_com() {
    HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    (void)hr;   // S_OK/S_FALSE/RPC_E_CHANGED_MODE are all fine (agile objects only)
}

static com_ptr<ID3DBlob> compile(const char* entry, const char* target) {
    com_ptr<ID3DBlob> code, err;
    HRESULT hr = D3DCompile(kHlsl, strlen(kHlsl), "wcgpu", nullptr, nullptr, entry, target,
                            D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, code.put(), err.put());
    if (FAILED(hr)) {
        wchar_t m[256];
        swprintf_s(m, L"D3DCompile %S: %S", entry, err ? (const char*)err->GetBufferPointer() : "");
        set_err(m, hr);
        return nullptr;
    }
    return code;
}

extern "C" {

__declspec(dllexport) const wchar_t* wcg_last_error() { return g_err; }

__declspec(dllexport) int wcg_init() {
    std::lock_guard<std::recursive_mutex> lk(g_lock);
    if (g_inited) return g_inited > 0 ? 1 : 0;
    g_inited = -1;
    try {
        ensure_com();
        if (!wgc::GraphicsCaptureSession::IsSupported()) { set_err(L"WGC not supported"); return 0; }
        if (!can_hide_border()) { set_err(L"capture border cannot be turned off"); return 0; }
        UINT flags = D3D11_CREATE_DEVICE_BGRA_SUPPORT;
        D3D_FEATURE_LEVEL fls[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0, D3D_FEATURE_LEVEL_10_1};
        HRESULT hr = D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, flags, fls, 3,
                                       D3D11_SDK_VERSION, g_dev.put(), nullptr, g_ctx.put());
        if (FAILED(hr)) { set_err(L"D3D11CreateDevice", hr); return 0; }
        auto dxgi = g_dev.as<IDXGIDevice>();
        com_ptr<IDXGIAdapter> ad;
        dxgi->GetAdapter(ad.put());
        DXGI_ADAPTER_DESC adesc{};
        ad->GetDesc(&adesc);
        if (adesc.VendorId == 0x1414 && adesc.DeviceId == 0x8c) {   // Microsoft Basic Render Driver
            set_err(L"software adapter only"); return 0;
        }
        hr = ad->GetParent(IID_PPV_ARGS(g_factory.put()));
        if (FAILED(hr)) { set_err(L"IDXGIFactory2", hr); return 0; }
        hr = DCompositionCreateDevice(dxgi.get(), IID_PPV_ARGS(g_dcomp.put()));
        if (FAILED(hr)) { set_err(L"DCompositionCreateDevice", hr); return 0; }
        winrt::com_ptr<::IInspectable> insp;
        hr = CreateDirect3D11DeviceFromDXGIDevice(dxgi.get(), insp.put());
        if (FAILED(hr)) { set_err(L"CreateDirect3D11DeviceFromDXGIDevice", hr); return 0; }
        g_rtdev = insp.as<wd3d::IDirect3DDevice>();
        auto vs = compile("VS", "vs_5_0");
        auto pd = compile("PS_Down", "ps_5_0");
        auto pg = compile("PS_Gauss", "ps_5_0");
        auto pf = compile("PS_Final", "ps_5_0");
        auto pp = compile("PS_Spots", "ps_5_0");
        if (!vs || !pd || !pg || !pf || !pp) return 0;
        g_dev->CreateVertexShader(vs->GetBufferPointer(), vs->GetBufferSize(), nullptr, g_vs.put());
        g_dev->CreatePixelShader(pd->GetBufferPointer(), pd->GetBufferSize(), nullptr, g_psDown.put());
        g_dev->CreatePixelShader(pg->GetBufferPointer(), pg->GetBufferSize(), nullptr, g_psGauss.put());
        g_dev->CreatePixelShader(pf->GetBufferPointer(), pf->GetBufferSize(), nullptr, g_psFinal.put());
        g_dev->CreatePixelShader(pp->GetBufferPointer(), pp->GetBufferSize(), nullptr, g_psSpots.put());
        D3D11_SAMPLER_DESC sd{};
        sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
        sd.ComparisonFunc = D3D11_COMPARISON_NEVER; sd.MaxLOD = D3D11_FLOAT32_MAX;
        sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
        g_dev->CreateSamplerState(&sd, g_lin.put());
        sd.Filter = D3D11_FILTER_MIN_MAG_MIP_POINT;
        g_dev->CreateSamplerState(&sd, g_pnt.put());
        D3D11_BUFFER_DESC bd{};
        bd.ByteWidth = sizeof(CB); bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        hr = g_dev->CreateBuffer(&bd, nullptr, g_cb.put());
        if (FAILED(hr) || !g_vs || !g_psDown || !g_psGauss || !g_psFinal || !g_psSpots || !g_lin || !g_pnt) {
            set_err(L"create resources", hr); return 0;
        }
        g_inited = 1;
        return 1;
    } catch (winrt::hresult_error const& e) {
        set_err(L"init exception", e.code());
    } catch (...) {
        set_err(L"init exception");
    }
    return 0;
}

// allow_border: 0 = fail if the yellow capture border cannot be turned off.
__declspec(dllexport) void* wcg_create(HWND target, HWND cover, const WcgParams* prm, int allow_border) {
    if (g_inited <= 0 || g_dev_lost || !prm) return nullptr;
    std::shared_ptr<Cover> c;
    try {
        ensure_com();
        c = std::make_shared<Cover>();
        c->target = target; c->out.hwnd = cover;
        auto interop = winrt::get_activation_factory<wgc::GraphicsCaptureItem, IGraphicsCaptureItemInterop>();
        wgc::GraphicsCaptureItem item{nullptr};
        HRESULT hr = interop->CreateForWindow(target, winrt::guid_of<wgc::GraphicsCaptureItem>(),
                                              winrt::put_abi(item));
        if (FAILED(hr) || !item) { set_err(L"CreateForWindow", hr); return nullptr; }
        c->item = item;
        auto size = item.Size();
        if (size.Width < 1 || size.Height < 1) size = {1, 1};
        c->pool_size = size;
        if (!c->start(allow_border != 0)) { c->close(); return nullptr; }
        std::weak_ptr<Cover> wk = c;
        c->tok_closed = item.Closed([wk](auto&&, auto&&) {
            if (auto s = wk.lock()) s->error = -1;
        });
        {
            std::lock_guard<std::recursive_mutex> lk(g_lock);
            c->p = *prm;
            c->have_params = true;
            if (!c->out.ensure(prm->cover_w, prm->cover_h)) { c->close(); return nullptr; }
            c->fill_gray();
        }
        c->session.StartCapture();
        return new Handle{c};
    } catch (winrt::hresult_error const& e) {
        set_err(L"create exception", e.code());
    } catch (...) {
        set_err(L"create exception");
    }
    try { if (c) c->close(); } catch (...) {}
    return nullptr;
}

// Update parameters and re-render from the last captured frame (synchronous: when this returns
// the swapchain has the new size and content). all = 0: only what changed (moving spots leave the cover alone).
__declspec(dllexport) int wcg_set(void* h, const WcgParams* prm, int all) {
    if (!h || !prm) return 0;
    try {
        auto c = ((Handle*)h)->c;
        std::lock_guard<std::recursive_mutex> lk(g_lock);
        if (c->closed) return 0;
        const bool spots_only = !all && c->have_params && c->p.view && prm->view &&
                                !memcmp(&c->p, prm, offsetof(WcgParams, nspots));
        c->p = *prm;
        if (prm->mode != 3) c->pic = Tex();
        if (spots_only) c->render_view(); else c->render();
        return c->error.load() < 0 ? 0 : 1;
    } catch (...) {
        return 0;
    }
}

// The window for the spots alone (created with WS_EX_NOREDIRECTIONBITMAP; the caller keeps it exactly on top of the cover and out
// of captures). Used while WcgParams.view is 1. Null takes it away; do that before destroying the window.
__declspec(dllexport) int wcg_view(void* h, HWND hwnd) {
    if (!h) return 0;
    try {
        auto c = ((Handle*)h)->c;
        std::lock_guard<std::recursive_mutex> lk(g_lock);
        if (c->closed) return 0;
        if (c->view.hwnd != hwnd) { c->view.drop(); c->view.hwnd = hwnd; }
        return 1;
    } catch (...) {
        return 0;
    }
}

// The picture for mode 3 (BGRX, w*4 bytes per row, normally the size of the cover). Shown by the next wcg_set.
__declspec(dllexport) int wcg_picture(void* h, const void* bits, int w, int hgt) {
    if (!h || !bits || w < 1 || hgt < 1) return 0;
    try {
        auto c = ((Handle*)h)->c;
        std::lock_guard<std::recursive_mutex> lk(g_lock);
        if (c->closed || g_dev_lost || !c->pic.ensure(w, hgt, false)) return 0;
        g_ctx->UpdateSubresource(c->pic.t.get(), 0, nullptr, bits, (UINT)w * 4, 0);
        return 1;
    } catch (...) {
        return 0;
    }
}

// >= 0: number of renders with real content. <0: error (-1 target closed, -2 device lost,
// -3 resource failure, -4 frame failure).
__declspec(dllexport) int wcg_status(void* h, int* last_w, int* last_h) {
    if (!h) return -5;
    auto c = ((Handle*)h)->c;
    c->restart_if_cut();
    if (last_w) *last_w = c->last_w;
    if (last_h) *last_h = c->last_h;
    // A static target presents nothing, so a driver reset must be looked for here.
    if (!g_dev_lost && g_dev && FAILED(g_dev->GetDeviceRemovedReason())) g_dev_lost = 1;
    if (g_dev_lost) return -2;
    int e = c->error;
    return e < 0 ? e : c->frames.load();
}

__declspec(dllexport) void wcg_destroy(void* h) {
    if (!h) return;
    try {
        auto hd = (Handle*)h;
        hd->c->close();
        delete hd;
    } catch (...) {}
}

// Call before the process exits: starts the background capture teardowns that are still waiting and waits for them, up to
// timeout_ms (at most half a second). One that hangs from earlier does not hold up quitting.
__declspec(dllexport) void wcg_shutdown(int timeout_ms) {
    SetEvent(g_quitting);
    const ULONGLONG begin = GetTickCount64(), limit = (ULONGLONG)std::clamp(timeout_ms, 0, 500);
    for (;; Sleep(10)) {
        std::lock_guard<std::mutex> lk(g_closing_lock);
        const ULONGLONG now = GetTickCount64();
        if (g_closing.empty() || now - begin >= limit || now >= *g_closing.rbegin() + limit) break;
    }
    ResetEvent(g_quitting);
    std::lock_guard<std::recursive_mutex> lk(g_lock);
    try {
        if (g_ctx) { g_ctx->ClearState(); g_ctx->Flush(); }
    } catch (...) {}
}

// A side button of the mouse (1 = back, 2 = forward) as a shortcut: hwnd gets WM_HOTKEY 7, other programs do not see the button.
// no = 0 stops it. Called from one thread only.
static HANDLE g_mouse_thread = nullptr;
static DWORD g_mouse_tid = 0;
static HWND g_mouse_to = nullptr;
static int g_mouse_no = 0;

static LRESULT CALLBACK mouse_proc(int code, WPARAM wp, LPARAM lp) {
    if (code == HC_ACTION && (wp == WM_XBUTTONDOWN || wp == WM_XBUTTONUP) &&
        HIWORD(((const MSLLHOOKSTRUCT*)lp)->mouseData) == g_mouse_no) {
        if (wp == WM_XBUTTONDOWN) PostMessageW(g_mouse_to, WM_HOTKEY, 7, 0);
        return 1;
    }
    return CallNextHookEx(nullptr, code, wp, lp);
}

static DWORD WINAPI mouse_thread(LPVOID ready) {
    HMODULE me = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCWSTR)&mouse_proc, &me);
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
    MSG m;
    PeekMessageW(&m, nullptr, WM_USER, WM_USER, PM_NOREMOVE);
    HHOOK hook = SetWindowsHookExW(WH_MOUSE_LL, mouse_proc, me, 0);
    SetEvent((HANDLE)ready);
    if (!hook) return 0;
    while (GetMessageW(&m, nullptr, 0, 0) > 0) {}
    UnhookWindowsHookEx(hook);
    return 1;
}

__declspec(dllexport) int wcg_mouse(HWND hwnd, int no) {
    if (g_mouse_thread) {
        PostThreadMessageW(g_mouse_tid, WM_QUIT, 0, 0);
        WaitForSingleObject(g_mouse_thread, 1000);
        CloseHandle(g_mouse_thread);
        g_mouse_thread = nullptr;
    }
    if (!no) return 1;
    g_mouse_to = hwnd;
    g_mouse_no = no;
    HANDLE ready = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    if (!ready) return 0;
    g_mouse_thread = CreateThread(nullptr, 0, mouse_thread, ready, 0, &g_mouse_tid);
    if (g_mouse_thread) WaitForSingleObject(ready, INFINITE);
    CloseHandle(ready);
    return g_mouse_thread && WaitForSingleObject(g_mouse_thread, 0) == WAIT_TIMEOUT;
}

}  // extern "C"

BOOL WINAPI DllMain(HINSTANCE, DWORD reason, LPVOID reserved) {
    if (reason == DLL_PROCESS_DETACH && reserved) {
        // Process is exiting: other threads are already gone and COM may be torn down. Do not
        // release D3D/DComp/WinRT objects from static destructors; let the OS reclaim them.
        g_dev.detach(); g_ctx.detach(); g_factory.detach(); g_dcomp.detach();
        g_vs.detach(); g_psDown.detach(); g_psGauss.detach(); g_psFinal.detach(); g_psSpots.detach();
        g_lin.detach(); g_pnt.detach(); g_cb.detach();
        winrt::detach_abi(g_rtdev);
    }
    return TRUE;
}
