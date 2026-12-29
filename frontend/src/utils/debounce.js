// Trailing-edge debounce (what the views used from lodash, without its 69 KB bundle chunk):
// the function runs once, `wait` ms after the last call, with that call's arguments.
export function debounce(fn, wait = 0) {
  let timer = null
  function debounced(...args) {
    if (timer !== null) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = null
      fn.apply(this, args)
    }, wait)
  }
  debounced.cancel = () => {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }
  return debounced
}
