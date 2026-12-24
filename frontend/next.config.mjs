const nextConfig = {
  async rewrites() {
    return [
      { source: "/api/:path*", destination: (process.env.INTERNAL_API_ORIGIN || "http://backend:8000") + "/api/:path*" },
    ];
  },
};

export default nextConfig;