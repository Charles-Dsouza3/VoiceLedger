export default {
  ...(process.env.STATIC_EXPORT === '1' ? {output:'export',distDir:'.next'} : {}),
  outputFileTracingRoot:process.cwd(),
  devIndicators:false
}
