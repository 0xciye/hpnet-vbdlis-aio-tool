const priceProduct = document.querySelector('#price-product');
if (priceProduct) {
  const priceFields = [...document.querySelectorAll('[data-price-field]')];
  const priceWrappers = Object.fromEntries([...document.querySelectorAll('[data-price-wrapper]')]
    .map((wrapper) => [wrapper.dataset.priceWrapper, wrapper]));
  const standaloneProducts = new Set(['HPNET', 'VBDLIS']);
  const camel = (value) => value.replace(/(^|-)([a-z])/g, (_, __, letter) => letter.toUpperCase());
  const syncPrices = () => {
    const option = priceProduct.selectedOptions[0];
    const standalone = standaloneProducts.has(option?.dataset.productCode);
    for (const field of priceFields) {
      const unsupported = standalone && field.dataset.priceField !== 'month';
      field.disabled = unsupported;
      if (unsupported) field.value = '';
      else field.value = option?.dataset[`price${camel(field.dataset.priceField)}`] || '';
      if (priceWrappers[field.dataset.priceField]) {
        priceWrappers[field.dataset.priceField].hidden = unsupported;
      }
    }
  };
  priceProduct.addEventListener('change', syncPrices);
  syncPrices();
}

const sidebar = document.querySelector('#admin-sidebar');
const sidebarToggle = document.querySelector('[data-sidebar-toggle]');
const sidebarClose = document.querySelector('[data-sidebar-close]');
if (sidebar && sidebarToggle) {
  const setSidebar = (open) => {
    sidebar.classList.toggle('open', open);
    sidebarToggle.setAttribute('aria-expanded', String(open));
  };
  sidebarToggle.addEventListener('click', () => setSidebar(!sidebar.classList.contains('open')));
  sidebarClose?.addEventListener('click', () => setSidebar(false));
  sidebar.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => setSidebar(false)));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && sidebar.classList.contains('open')) {
      setSidebar(false);
      sidebarToggle.focus();
    }
  });
}

document.querySelectorAll('[data-open-drawer]').forEach((button) => {
  const drawer = document.getElementById(button.dataset.openDrawer);
  if (!drawer) return;
  button.addEventListener('click', () => drawer.showModal());
});
document.querySelectorAll('[data-close-drawer]').forEach((button) => {
  button.addEventListener('click', () => button.closest('dialog')?.close());
});
document.querySelectorAll('dialog.drawer').forEach((drawer) => {
  drawer.addEventListener('click', (event) => {
    if (event.target === drawer) drawer.close();
  });
});

document.querySelectorAll('[data-confirm]').forEach((form) => {
  form.addEventListener('submit', (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

document.querySelectorAll('[data-copy]').forEach((button) => {
  button.addEventListener('click', async () => {
    const label = button.textContent;
    button.setAttribute('aria-live', 'polite');
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      button.textContent = 'Đã sao chép';
    } catch {
      button.textContent = 'Không thể sao chép';
    }
    setTimeout(() => { button.textContent = label; }, 1400);
  });
});

document.querySelectorAll('form:has(input[name="key_mode"])').forEach((form) => {
  const productSelect = form.querySelector('[data-prefix-product]');
  const prefixInput = form.querySelector('input[name="key_prefix"]');
  const defaults = {HPNET: 'HPN', VBDLIS: 'VBDL', 'HPNET-VBDLIS': 'HPNET'};
  const syncPrefix = () => {
    const code = productSelect?.selectedOptions[0]?.dataset.productCode;
    if (prefixInput && productSelect?.value) {
      prefixInput.value = defaults[code] || 'HPNET';
    }
  };
  productSelect?.addEventListener('change', syncPrefix);
  syncPrefix();
  const updateKeyMode = () => {
    const custom = form.querySelector('input[name="key_mode"]:checked')?.value === 'custom';
    const generatedBox = form.querySelector('[data-key-generated]');
    const customBox = form.querySelector('[data-key-custom]');
    if (generatedBox) generatedBox.hidden = custom;
    if (customBox) customBox.hidden = !custom;
    const prefix = form.querySelector('input[name="key_prefix"]');
    const customKey = form.querySelector('input[name="custom_key"]');
    const quantity = form.querySelector('input[name="quantity"]');
    if (prefix) prefix.disabled = custom;
    if (customKey) customKey.disabled = !custom;
    if (quantity) {
      quantity.disabled = custom;
      if (custom) quantity.value = '1';
    }
  };
  form.querySelectorAll('input[name="key_mode"]').forEach((radio) =>
    radio.addEventListener('change', updateKeyMode));
  updateKeyMode();
});

document.querySelectorAll('[data-prefix-product]').forEach((select) => {
  if (select.form?.querySelector('input[name="key_mode"]')) return;
  const input = select.form?.querySelector('[data-prefix-input], input[name="key_prefix"]');
  if (!input) return;
  const defaults = {HPNET: 'HPN', VBDLIS: 'VBDL', 'HPNET-VBDLIS': 'HPNET'};
  const syncPrefix = () => {
    if (select.value) {
      input.value = defaults[select.selectedOptions[0]?.dataset.productCode] || 'HPNET';
    }
  };
  select.addEventListener('change', syncPrefix);
  syncPrefix();
});

document.querySelectorAll('[data-expiration-mode]').forEach((select) => {
  const form = select.form;
  const daysBox = form.querySelector('[data-expiration-days]');
  const exactBox = form.querySelector('[data-expiration-exact]');
  const update = () => {
    const exact = select.value === 'exact';
    const trial = select.value === 'trial_1day';
    const days = select.value === 'days';
    daysBox.hidden = !days;
    exactBox.hidden = !exact;
    daysBox.querySelector('input').disabled = !days;
    if (trial) daysBox.querySelector('input').value = '1';
    const exactInput = exactBox.querySelector('input');
    exactInput.disabled = !exact;
    exactInput.required = exact;
  };
  select.addEventListener('change', update);
  update();
});

document.querySelectorAll('[data-renewal-form]').forEach((form) => {
  const select = form.querySelector('[data-renewal-mode]');
  const fields = {
    days: form.querySelector('[data-renewal-days]'),
    months: form.querySelector('[data-renewal-months]'),
    exact: form.querySelector('[data-renewal-exact]'),
  };
  const update = () => {
    Object.entries(fields).forEach(([mode, field]) => {
      const active = select.value === mode;
      field.hidden = !active;
      const input = field.matches('input') ? field : field.querySelector('input');
      input.disabled = !active;
      input.required = active;
    });
  };
  select.addEventListener('change', update);
  update();
});

// Row menus float over the table on wide screens: keep one open at a time and
// close it on an outside click or Escape.
const rowMenus = [...document.querySelectorAll('details.row-menu')];
rowMenus.forEach((menu) => {
  menu.addEventListener('toggle', () => {
    if (menu.open) rowMenus.forEach((other) => { if (other !== menu) other.open = false; });
  });
});
document.addEventListener('click', (event) => {
  rowMenus.forEach((menu) => { if (menu.open && !menu.contains(event.target)) menu.open = false; });
});
document.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return;
  const open = rowMenus.find((menu) => menu.open);
  if (open) { open.open = false; open.querySelector('summary')?.focus(); }
});
