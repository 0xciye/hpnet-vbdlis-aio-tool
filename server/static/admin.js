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

document.querySelectorAll('[data-expiration-mode]').forEach((select) => {
  const form = select.form;
  const daysBox = form.querySelector('[data-expiration-days]');
  const exactBox = form.querySelector('[data-expiration-exact]');
  const update = () => {
    const exact = select.value === 'exact';
    const days = select.value === 'days';
    daysBox.hidden = !days;
    exactBox.hidden = !exact;
    daysBox.querySelector('input').disabled = !days;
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
