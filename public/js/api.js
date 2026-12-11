window.AltronAPI = (() => {
  let csrfToken = '';
  let onUnauthorized = null;

  function setCsrfToken(token) {
    csrfToken = token || '';
  }

  function getCsrfToken() {
    return csrfToken;
  }

  function setUnauthorizedHandler(fn) {
    onUnauthorized = fn;
  }

  async function apiFetch(url, options = {}) {
    const opts = {
      credentials: 'same-origin',
      ...options,
      headers: { ...(options.headers || {}) }
    };

    const method = (opts.method || 'GET').toUpperCase();
    if (method !== 'GET' && method !== 'HEAD') {
      if (csrfToken) opts.headers['X-CSRF-Token'] = csrfToken;
      if (opts.body && !(opts.body instanceof FormData) && !opts.headers['Content-Type']) {
        opts.headers['Content-Type'] = 'application/json';
      }
    }

    const res = await fetch(url, opts);
    if (res.status === 401 && typeof onUnauthorized === 'function') {
      onUnauthorized();
    }

    const contentType = res.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      const data = await res.json();
      if (!res.ok) {
        const err = new Error(data.error || `Request failed (${res.status})`);
        err.status = res.status;
        err.data = data;
        throw err;
      }
      return data;
    }

    if (!res.ok) {
      throw new Error(`Request failed (${res.status})`);
    }
    return res;
  }

  // Safe DOM element builder (prevents XSS)
  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined) continue;
      if (k === 'className') node.className = v;
      else if (k === 'textContent') node.textContent = v;
      else if (k.startsWith('on') && typeof v === 'function') {
        node.addEventListener(k.slice(2).toLowerCase(), v);
      } else if (k === 'href' || k === 'src') {
        const s = String(v);
        if (s.startsWith('/') || /^https?:\/\//i.test(s) || s.startsWith('blob:')) {
          node.setAttribute(k, s);
        }
      } else if (typeof v === 'boolean') {
        if (v) node.setAttribute(k, '');
      } else {
        node.setAttribute(k, String(v));
      }
    }
    const list = Array.isArray(children) ? children : [children];
    for (const child of list) {
      if (child === null || child === undefined) continue;
      if (typeof child === 'string' || typeof child === 'number') {
        node.appendChild(document.createTextNode(String(child)));
      } else {
        node.appendChild(child);
      }
    }
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function showToast(msg, type = 'info') {
    const container = document.getElementById('toastContainer');
    if (!container) return;
    const colors = { success: '#10b981', error: '#ef4444', warning: '#f59e0b', info: '#06b6d4' };
    const t = el('div', { className: 'toast', style: `border-left: 4px solid ${colors[type] || colors.info}` }, msg);
    container.appendChild(t);
    setTimeout(() => t.remove(), 4500);
  }

  return {
    apiFetch,
    setCsrfToken,
    getCsrfToken,
    setUnauthorizedHandler,
    el,
    clearNode,
    showToast
  };
})();
