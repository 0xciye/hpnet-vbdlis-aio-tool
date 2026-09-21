document.querySelectorAll('[data-confirm]').forEach((form) => {
  form.addEventListener('submit', (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

document.querySelectorAll('[data-copy]').forEach((button) => {
  button.addEventListener('click', async () => {
    await navigator.clipboard.writeText(button.dataset.copy);
    const label = button.textContent;
    button.textContent = 'Đã sao chép';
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
    if (prefix) prefix.disabled = custom;
    if (customKey) customKey.disabled = !custom;
  };
  form.querySelectorAll('input[name="key_mode"]').forEach((radio) =>
    radio.addEventListener('change', updateKeyMode));
  updateKeyMode();
});
