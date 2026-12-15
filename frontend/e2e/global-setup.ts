// Waits until the API answers its health check through the screens server, so a cold server
// does not fail the first test, and so a missing API gives one clear message.
export default async function globalSetup() {
  const base = process.env.E2E_BASE_URL ?? 'http://localhost:5180'
  const deadline = Date.now() + 60_000
  let last = ''
  while (Date.now() < deadline) {
    try {
      const r = await fetch(`${base}/api/v1/health`)
      if (r.ok) return
      last = `health returned ${r.status}`
    } catch (e) {
      last = String(e)
    }
    await new Promise((done) => setTimeout(done, 1000))
  }
  throw new Error(`API not ready at ${base}/api/v1/health (${last}). Start the API on 8030 and the screens on 5180.`)
}
