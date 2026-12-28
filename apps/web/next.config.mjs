import path from "node:path";

const config = {
  output: "standalone",
  outputFileTracingRoot: path.resolve(import.meta.dirname, "../.."),
  devIndicators: false,
};

export default config;
