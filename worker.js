import { quantize } from "./core.js";
self.onmessage = ({ data }) => {
  try {
    self.postMessage({
      id: data.id,
      results: ["nearest", "ordered", "diffusion"].map((method) =>
        quantize(data.image, { ...data.options, method }),
      ),
    });
  } catch (e) {
    self.postMessage({ id: data.id, error: e.message });
  }
};
