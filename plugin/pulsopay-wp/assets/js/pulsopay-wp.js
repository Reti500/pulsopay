(function () {
	'use strict';

	var globalCfg = window.pulsoPayWpGlobal;
	if (!globalCfg || !globalCfg.ajaxUrl) {
		return;
	}

	function formatSeconds(totalSeconds) {
		var clamped = Math.max(0, Math.floor(totalSeconds));
		var mins = Math.floor(clamped / 60);
		var secs = clamped % 60;
		return (mins < 10 ? '0' : '') + mins + ':' + (secs < 10 ? '0' : '') + secs;
	}

	function initCard(card) {
		var setupView = card.querySelector('[data-role="setup-view"]');
		var chargeView = card.querySelector('[data-role="charge-view"]');
		var badgeEl = card.querySelector('[data-role="badge"]');
		var msgEl = card.querySelector('[data-role="message"]');
		var phoneWrap = card.querySelector('[data-role="phone-wrap"]');
		var phoneInput = card.querySelector('[data-role="phone-input"]');
		var startBtn = card.querySelector('[data-role="start-btn"]');
		var refEl = card.querySelector('[data-role="reference"]');
		var qrBoxEl = card.querySelector('[data-role="qr-box"]');
		var qrCanvasEl = card.querySelector('[data-role="qr-canvas"]');
		var pushInfoEl = card.querySelector('[data-role="push-info"]');
		var countdownEl = card.querySelector('[data-role="countdown"]');
		var deepLinkEl = card.querySelector('[data-role="deeplink"]');
		var reissueBtn = card.querySelector('[data-role="reissue-btn"]');
		var demoBtn = card.querySelector('[data-role="demo-btn"]');
		var radios = card.querySelectorAll('input[type="radio"]');

		var currentRef = '';
		var statusEndpoint = '';
		var expiresAt = 0;
		var pollTimer = null;
		var countdownTimer = null;
		var finished = false;

		function getSelectedMode() {
			for (var i = 0; i < radios.length; i++) {
				if (radios[i].checked) {
					return radios[i].value;
				}
			}
			return card.getAttribute('data-default-mode') || 'qr';
		}

		function setMessage(text) {
			if (msgEl) {
				msgEl.textContent = text || '';
			}
		}

		function setBadge(text, stateClass) {
			if (!badgeEl) return;
			badgeEl.textContent = text;
			badgeEl.className = 'pulsopay-wp-badge' + (stateClass ? ' pulsopay-wp-badge--' + stateClass : '');
		}

		function stopTimers() {
			finished = true;
			if (pollTimer) {
				clearInterval(pollTimer);
				pollTimer = null;
			}
			if (countdownTimer) {
				clearInterval(countdownTimer);
				countdownTimer = null;
			}
		}

		function handleExpired() {
			stopTimers();
			if (countdownEl) countdownEl.textContent = '00:00';
			setBadge('EXPIRADO', 'expired');
			setMessage('El cobro CoDi® expiró después de 10 minutos.');
			if (reissueBtn) reissueBtn.style.display = 'inline-block';
			if (demoBtn) demoBtn.disabled = true;
		}

		function handlePaid() {
			stopTimers();
			setBadge('PAGADO', 'paid');
			setMessage('¡Pago CoDi® confirmado! Muchas gracias.');
			if (reissueBtn) reissueBtn.style.display = 'none';
			if (demoBtn) demoBtn.style.display = 'none';
		}

		function updateCountdown() {
			if (finished || !countdownEl) return;
			var remaining = expiresAt - Math.floor(Date.now() / 1000);
			if (remaining <= 0) {
				handleExpired();
				return;
			}
			countdownEl.textContent = formatSeconds(remaining);
		}

		function pollStatus() {
			if (finished || !statusEndpoint) return;
			fetch(statusEndpoint, { method: 'GET', headers: { Accept: 'application/json' }, cache: 'no-store' })
				.then(function (r) { return r.ok ? r.json() : null; })
				.then(function (data) {
					if (!data || !data.status) return;
					if (data.status === 'PAID') handlePaid();
					else if (data.status === 'EXPIRED') handleExpired();
				})
				.catch(function () {});
		}

		function startCharge() {
			var mode = getSelectedMode();
			var phone = phoneInput ? phoneInput.value.replace(/\D+/g, '') : '';
			if (mode === 'push' && phone.length !== 10) {
				setMessage('Ingresa un número celular válido de 10 dígitos.');
				return;
			}

			if (startBtn) startBtn.disabled = true;
			if (reissueBtn) reissueBtn.disabled = true;
			setMessage('Generando cobro CoDi®...');

			var formData = new FormData();
			formData.append('action', 'pulsopay_wp_create_charge');
			formData.append('nonce', globalCfg.nonce);
			formData.append('amount_cents', card.getAttribute('data-amount-cents'));
			formData.append('concept', card.getAttribute('data-concept'));
			formData.append('token', card.getAttribute('data-token'));
			formData.append('mode', mode);
			formData.append('phone', phone);

			fetch(globalCfg.ajaxUrl, { method: 'POST', credentials: 'same-origin', body: formData })
				.then(function (r) { return r.json(); })
				.then(function (json) {
					if (!json || !json.success || !json.data) {
						var err = (json && json.data && json.data.message) ? json.data.message : 'No fue posible generar el cobro.';
						setMessage(err);
						if (startBtn) startBtn.disabled = false;
						if (reissueBtn) reissueBtn.disabled = false;
						return;
					}

					var d = json.data;
					currentRef = d.pey_reference;
					statusEndpoint = d.statusEndpoint;
					expiresAt = d.expires_at;
					finished = false;

					if (setupView) setupView.style.display = 'none';
					if (chargeView) chargeView.style.display = 'block';
					if (reissueBtn) {
						reissueBtn.style.display = 'none';
						reissueBtn.disabled = false;
					}
					if (demoBtn) demoBtn.disabled = false;
					if (refEl) refEl.textContent = 'Referencia: ' + currentRef;

					if (d.charge_type === 'push') {
						if (qrBoxEl) qrBoxEl.style.display = 'none';
						if (pushInfoEl) pushInfoEl.style.display = 'block';
					} else {
						if (pushInfoEl) pushInfoEl.style.display = 'none';
						if (qrBoxEl) qrBoxEl.style.display = 'block';
						if (qrCanvasEl && d.qr_data) {
							qrCanvasEl.innerHTML = '';
							if (d.qr_data.indexOf('data:image/') === 0 || d.qr_data.indexOf('https://') === 0) {
								var img = document.createElement('img');
								img.src = d.qr_data;
								img.alt = 'Código QR CoDi';
								qrCanvasEl.appendChild(img);
							} else if (typeof window.QRCode === 'function') {
								new window.QRCode(qrCanvasEl, {
									text: d.qr_data,
									width: 220,
									height: 220,
									colorDark: '#0f172a',
									colorLight: '#ffffff',
									correctLevel: window.QRCode.CorrectLevel.M
								});
							}
						}
					}

					if (deepLinkEl) {
						if (d.deep_link) {
							deepLinkEl.href = d.deep_link;
							deepLinkEl.style.display = 'inline-block';
						} else {
							deepLinkEl.style.display = 'none';
						}
					}

					setBadge('PENDIENTE', 'pending');
					setMessage('Esperando confirmación de tu banco...');
					updateCountdown();
					countdownTimer = setInterval(updateCountdown, 1000);
					pollTimer = setInterval(pollStatus, 3000);
				})
				.catch(function () {
					setMessage('No fue posible conectar con el servidor.');
					if (startBtn) startBtn.disabled = false;
				});
		}

		for (var i = 0; i < radios.length; i++) {
			radios[i].addEventListener('change', function () {
				if (phoneWrap) {
					phoneWrap.style.display = getSelectedMode() === 'push' ? 'block' : 'none';
				}
			});
		}

		if (startBtn) startBtn.addEventListener('click', startCharge);
		if (reissueBtn) reissueBtn.addEventListener('click', startCharge);

		if (demoBtn && globalCfg.demoMode) {
			demoBtn.addEventListener('click', function () {
				if (!currentRef) return;
				demoBtn.disabled = true;
				setMessage('Simulando pago CoDi®...');
				var formData = new FormData();
				formData.append('action', 'pulsopay_wp_simulate_payment');
				formData.append('nonce', globalCfg.nonce);
				formData.append('pey_reference', currentRef);

				fetch(globalCfg.ajaxUrl, { method: 'POST', credentials: 'same-origin', body: formData })
					.then(function (r) { return r.json(); })
					.then(function (json) {
						if (json && json.success) {
							pollStatus();
						} else {
							var err = (json && json.data && json.data.message) ? json.data.message : 'Error al simular pago.';
							setMessage(err);
							demoBtn.disabled = false;
						}
					})
					.catch(function () {
						setMessage('No fue posible simular el pago.');
						demoBtn.disabled = false;
					});
			});
		}
	}

	var cards = document.querySelectorAll('.pulsopay-wp-card');
	for (var i = 0; i < cards.length; i++) {
		initCard(cards[i]);
	}
})();
