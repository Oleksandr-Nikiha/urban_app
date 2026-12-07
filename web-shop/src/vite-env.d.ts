/// <reference types="vite/client" />

declare module "virtual:brand" {
  const brand: import("./brand/types.ts").BrandConfig;
  export default brand;
}
