import type { NextConfig } from "next";

const isStaticExport = process.env.NEXT_STATIC_EXPORT === "1";

const nextConfig: NextConfig = isStaticExport
  ? {
      output: "export",
      images: { unoptimized: true },
    }
  : {
      async rewrites() {
        const backend = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8080";
        return [
          {
            source: "/api/:path*",
            destination: `${backend}/api/:path*`,
          },
        ];
      },
    };

export default nextConfig;

