import nextCoreWebVitals from "eslint-config-next/core-web-vitals";

const config = [
  { ignores: [".next/**", "node_modules/**", "next-env.d.ts"] },
  ...nextCoreWebVitals,
  {
    rules: {
      // Thumbnails come from arbitrary platform CDNs; plain <img> avoids an image-proxy attack surface.
      "@next/next/no-img-element": "off",
    },
  },
];

export default config;
