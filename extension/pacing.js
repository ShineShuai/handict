// The pause between site requests, as in fetch.py: normally distributed within [low, high].
export const DELAY = [10, 20]; // seconds
export const END = 0.95; // the progress bar reaches the end only when the page has arrived

export function randomDelay(low, high, random = Math.random) {
  for (;;) {
    const normal = Math.sqrt(-2 * Math.log(1 - random())) * Math.cos(2 * Math.PI * random());
    const delay = (low + high) / 2 + (normal * (high - low)) / 6;
    if (delay >= low && delay <= high) return delay; // outliers are drawn again
  }
}
