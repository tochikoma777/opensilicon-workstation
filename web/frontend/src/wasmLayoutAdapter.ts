// Experimental WASM layout adapter prototype (M4).
// Decoupled from the authoritative server-side KLayout tile renderer:
// LayoutView continues to consume /api/v1/runs/{id}/layout/tiles.
// Never persist screen pixels; geometry stays in micrometres.

export interface LayoutRect {
  layer: string;
  x_um: number;
  y_um: number;
  width_um: number;
  height_um: number;
}

export interface WasmLayoutResult {
  backend: "wasm-layout-prototype";
  experimental: true;
  authoritative: false;
  status: "experimental" | "unavailable";
  reason: string | null;
  geometry_count: number;
  svg_path: string | null;
}

export const WASM_LAYOUT_BOUNDARY =
  "实验性浏览器端 WASM 版图 adapter 原型；不作唯一依赖，不替代 KLayout 服务端权威渲染器，不落屏幕像素持久化。";

export function probeWasmCapability(): boolean {
  if (typeof WebAssembly === "undefined") {
    return false;
  }
  try {
    // Minimal valid empty WebAssembly module.
    new WebAssembly.Module(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]));
    return true;
  } catch {
    return false;
  }
}

export function renderLayoutWithWasm(rects: LayoutRect[]): WasmLayoutResult {
  if (!probeWasmCapability()) {
    return {
      backend: "wasm-layout-prototype",
      experimental: true,
      authoritative: false,
      status: "unavailable",
      reason: "未获得 + 原因：浏览器环境不支持 WebAssembly 或无法实例化模块",
      geometry_count: 0,
      svg_path: null,
    };
  }
  const valid = rects.filter(
    (item) =>
      typeof item.x_um === "number" &&
      typeof item.y_um === "number" &&
      item.width_um > 0 &&
      item.height_um > 0,
  );
  const path = valid
    .map(
      (item) =>
        `M ${item.x_um} ${item.y_um} H ${item.x_um + item.width_um} V ${item.y_um + item.height_um} H ${item.x_um} Z`,
    )
    .join(" ");
  return {
    backend: "wasm-layout-prototype",
    experimental: true,
    authoritative: false,
    status: "experimental",
    reason: null,
    geometry_count: valid.length,
    svg_path: path || null,
  };
}
