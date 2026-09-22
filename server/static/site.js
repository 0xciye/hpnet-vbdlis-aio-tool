document.querySelectorAll('[data-copy]').forEach((button) => {
  button.addEventListener('click', async () => {
    const original = button.textContent;
    button.setAttribute('aria-live', 'polite');
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      button.textContent = 'Đã sao chép';
    } catch {
      button.textContent = 'Không thể sao chép';
    }
    setTimeout(() => { button.textContent = original; }, 1800);
  });
});

document.querySelectorAll('[data-submit-once]').forEach((form) => {
  form.addEventListener('submit', (event) => {
    if (form.dataset.submitting) {
      event.preventDefault();
      return;
    }
    form.dataset.submitting = 'true';
    const button = form.querySelector('button[type="submit"]');
    if (button) {
      button.disabled = true;
      button.textContent = 'Đang tạo mã QR…';
    }
  });
});

document.querySelectorAll('.buy-form').forEach((form) => {
  const quantity = form.querySelector('[data-quantity]');
  const total = form.querySelector('[data-order-total]');
  const supportAddon = form.querySelector('[data-support-addon]');
  const updateTotal = () => {
    const selected = form.querySelector('input[name="plan_id"]:checked');
    const amount = Number(selected?.dataset.planAmount || 0);
    const count = Math.max(1, Math.min(100, Number(quantity?.value || 1)));
    if (quantity) quantity.value = String(count);
    const addon = selected?.dataset.planCode === 'MONTH' &&
      selected?.dataset.productCode === 'HPNET-VBDLIS' && supportAddon?.checked ? 500000 : 0;
    if (supportAddon) {
      supportAddon.disabled = !(selected?.dataset.planCode === 'MONTH' &&
        selected?.dataset.productCode === 'HPNET-VBDLIS');
      if (supportAddon.disabled) supportAddon.checked = false;
    }
    if (total) total.textContent = `${new Intl.NumberFormat('vi-VN').format((amount + addon) * count)} đ`;
  };
  form.querySelectorAll('input[name="plan_id"]').forEach((input) => input.addEventListener('change', updateTotal));
  quantity?.addEventListener('input', updateTotal);
  supportAddon?.addEventListener('change', updateTotal);
  updateTotal();
});

const menuButton = document.querySelector('.nav-toggle');
const menu = document.querySelector('#primary-nav');
if (menuButton && menu) {
  const closeMenu = () => {
    menu.classList.remove('open');
    menuButton.setAttribute('aria-expanded', 'false');
  };
  menuButton.addEventListener('click', () => {
    const open = menu.classList.toggle('open');
    menuButton.setAttribute('aria-expanded', String(open));
  });
  menu.querySelectorAll('a').forEach((link) => link.addEventListener('click', closeMenu));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && menu.classList.contains('open')) {
      closeMenu();
      menuButton.focus();
    }
  });
  document.addEventListener('click', (event) => {
    if (!menu.contains(event.target) && !menuButton.contains(event.target)) closeMenu();
  });
}

const paymentPage = document.querySelector('[data-payment-page]');
if (paymentPage?.dataset.paymentStatus === 'PENDING') {
  const countdown = paymentPage.querySelector('[data-countdown]');
  const expiresAt = new Date(paymentPage.dataset.paymentExpires).getTime();
  const updateCountdown = () => {
    const remaining = Math.max(0, expiresAt - Date.now());
    const minutes = Math.floor(remaining / 60000);
    const seconds = Math.floor((remaining % 60000) / 1000);
    if (countdown) countdown.textContent = `${minutes}:${String(seconds).padStart(2, '0')}`;
    if (remaining === 0) location.reload();
  };
  updateCountdown();
  setInterval(updateCountdown, 1000);
  setInterval(async () => {
    const statusBox = paymentPage.querySelector('.payment-wait');
    const statusText = paymentPage.querySelector('[data-payment-status-text]');
    try {
      const response = await fetch(`/api/v1/payments/${paymentPage.dataset.paymentToken}/status`, { cache: 'no-store' });
      if (response.ok && (await response.json()).status !== 'PENDING') location.reload();
      if (!response.ok) throw new Error('status request failed');
      statusBox?.classList.remove('offline');
      if (statusText) statusText.textContent = 'Đang chờ SePay xác nhận giao dịch…';
    } catch {
      statusBox?.classList.add('offline');
      if (statusText) statusText.textContent = 'Mạng đang gián đoạn. Hệ thống sẽ tự thử lại…';
    }
  }, 3000);
}
