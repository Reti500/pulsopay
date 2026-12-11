(function () {
	'use strict';

	var cfg = window.pulsoPayWizardCfg;
	if (!cfg || !cfg.ajaxUrl) {
		return;
	}

	var step1 = document.getElementById('pp-wiz-step-1');
	var step2 = document.getElementById('pp-wiz-step-2');
	var step3 = document.getElementById('pp-wiz-step-3');
	var feedback = document.getElementById('pp-wiz-feedback');

	var planSelect = document.getElementById('pp-wiz-plan');
	var payModeSelect = document.getElementById('pp-wiz-pay-mode');
	var phoneRow = document.getElementById('pp-wiz-phone-row');
	var phoneInput = document.getElementById('pp-wiz-phone');

	var startCloudBtn = document.getElementById('pp-wiz-start-cloud');
	var saveShBtn = document.getElementById('pp-wiz-save-sh');
	var finishBtn = document.getElementById('pp-wiz-finish');
	var backBtn = document.getElementById('pp-wiz-back');
	var reissueBtn = document.getElementById('pp-wiz-reissue');

	var qrEl = document.getElementById('pp-wiz-qr');
	var pushMsgEl = document.getElementById('pp-wiz-push-msg');
	var chargeSummaryEl = document.getElementById('pp-wiz-charge-summary');
	var pollStatusEl = document.getElementById('pp-wiz-poll-status');
	var badgeEl = document.getElementById('pp-wiz-badge');
	var countdownEl = document.getElementById('pp-wiz-countdown');

	var pollTimer = null;
	var countdownTimer = null;
	var currentExpiresAt = 0;

	function formatSeconds(totalSeconds) {
		var clamped = Math.max(0, Math.floor(totalSeconds));
		var mins = Math.floor(clamped / 60);
		var secs = clamped % 60;
		return (mins < 10 ? '0' : '') + mins + ':' + (secs < 10 ? '0' : '') + secs;
	}

	function setBadge(state) {
		if (!badgeEl) return;
		if (state === 'PAID') {
			badgeEl.textContent = 'APROBADO Y PAGADO';
			badgeEl.style.background = '#d1fae5';
			badgeEl.style.color = '#065f46';
		} else if (state === 'EXPIRED') {
			badgeEl.textContent = 'EXPIRADO';
			badgeEl.style.background = '#fee2e2';
			badgeEl.style.color = '#991b1b';
		} else {
			badgeEl.textContent = 'PENDIENTE';
			badgeEl.style.background = '#fef3c7';
			badgeEl.style.color = '#92400e';
		}
	}

	function stopTimers() {
		if (pollTimer) {
			clearInterval(pollTimer);
			pollTimer = null;
		}
		if (countdownTimer) {
			clearInterval(countdownTimer);
			countdownTimer = null;
		}
	}

	function showFeedback(text, isError) {
		if (!feedback) return;
		feedback.style.color = isError ? '#b91c1c' : '#047857';
		feedback.textContent = text || '';
	}

	function showStep(n) {
		if (step1) step1.style.display = n === 1 ? 'block' : 'none';
		if (step2) step2.style.display = n === 2 ? 'block' : 'none';
		if (step3) step3.style.display = n === 3 ? 'block' : 'none';
	}

	function postAjax(action, fields, onSuccess, onError) {
		var fd = new FormData();
		fd.append('action', action);
		fd.append('nonce', cfg.nonce);
		Object.keys(fields).forEach(function (k) {
			fd.append(k, fields[k]);
		});

		fetch(cfg.ajaxUrl, { method: 'POST', credentials: 'same-origin', body: fd })
			.then(function (r) { return r.json(); })
			.then(function (json) {
				if (json && json.success) {
					onSuccess(json.data || {});
				} else {
					var msg = (json && json.data && json.data.message) ? json.data.message : 'Error inesperado.';
					onError(msg);
				}
			})
			.catch(function () {
				onError('No se pudo conectar con WordPress.');
			});
	}

	if (payModeSelect && phoneRow) {
		payModeSelect.addEventListener('change', function () {
			phoneRow.style.display = payModeSelect.value === 'push' ? 'block' : 'none';
		});
	}

	if (saveShBtn) {
		saveShBtn.addEventListener('click', function () {
			var url = document.getElementById('pp-wiz-sh-url').value.trim();
			var secret = document.getElementById('pp-wiz-sh-secret').value.trim();
			saveShBtn.disabled = true;
			showFeedback('Guardando configuración Self-Hosted...', false);
			postAjax(
				'pulsopay_wizard_save_self_hosted',
				{ aws_api_url: url, shared_secret: secret },
				function () {
					showFeedback('Configuración AWS guardada.', false);
					showStep(3);
				},
				function (err) {
					saveShBtn.disabled = false;
					showFeedback(err, true);
				}
			);
		});
	}

	function handleExpired() {
		stopTimers();
		setBadge('EXPIRED');
		if (countdownEl) countdownEl.textContent = '00:00';
		if (pollStatusEl) pollStatusEl.textContent = 'El cobro expiró después de 10 minutos. Puedes generar un nuevo QR o volver a los planes.';
		if (reissueBtn) reissueBtn.style.display = 'inline-block';
		showFeedback('Cobro expirado.', true);
	}

	function updateCountdown() {
		if (!countdownEl || !currentExpiresAt) return;
		var remaining = currentExpiresAt - Math.floor(Date.now() / 1000);
		if (remaining <= 0) {
			handleExpired();
			return;
		}
		countdownEl.textContent = formatSeconds(remaining);
	}

	function startPollingActivation(reference, expiresAt) {
		stopTimers();
		currentExpiresAt = expiresAt || (Math.floor(Date.now() / 1000) + 600);
		setBadge('PENDING');
		if (reissueBtn) reissueBtn.style.display = 'none';
		if (pollStatusEl) pollStatusEl.textContent = 'Esperando confirmación de pago CoDi®...';

		updateCountdown();
		countdownTimer = setInterval(updateCountdown, 1000);

		pollTimer = setInterval(function () {
			postAjax(
				'pulsopay_wizard_check_activation',
				{ reference: reference },
				function (data) {
					if (data.status === 'PAID') {
						stopTimers();
						setBadge('PAID');
						if (pollStatusEl) pollStatusEl.textContent = '¡Pago aprobado y confirmado! Activando tu licencia...';
						showFeedback('Licencia PulsoPay Cloud activada correctamente.', false);
						setTimeout(function () {
							showStep(3);
						}, 900);
					} else if (data.status === 'EXPIRED') {
						handleExpired();
					}
				},
				function () {}
			);
		}, 3000);
	}

	function startCloudSubscription() {
		var plan = planSelect ? planSelect.value : 'cloud_monthly';
		var mode = payModeSelect ? payModeSelect.value : 'qr';
		var phone = phoneInput ? phoneInput.value.trim() : '';

		if (startCloudBtn) startCloudBtn.disabled = true;
		if (reissueBtn) reissueBtn.disabled = true;
		showFeedback('Generando cobro CoDi® de activación...', false);

		postAjax(
			'pulsopay_wizard_subscribe_cloud',
			{ plan: plan, type: mode, phone: phone },
			function (data) {
				showFeedback('', false);
				showStep(2);
				if (startCloudBtn) startCloudBtn.disabled = false;
				if (reissueBtn) reissueBtn.disabled = false;

				var mxn = ((data.amount_cents || 1) / 100).toFixed(2);
				if (chargeSummaryEl) {
					chargeSummaryEl.textContent = 'Plan ' + data.plan + ' · Monto: $' + mxn + ' MXN · Ref: ' + data.pey_reference;
				}

				if (data.charge_type === 'push') {
					if (qrEl) qrEl.innerHTML = '';
					if (pushMsgEl) pushMsgEl.style.display = 'block';
				} else if (qrEl && data.qr_data) {
					if (pushMsgEl) pushMsgEl.style.display = 'none';
					qrEl.innerHTML = '';
					if (typeof window.QRCode === 'function') {
						new window.QRCode(qrEl, {
							text: data.qr_data,
							width: 220,
							height: 220,
							colorDark: '#0f172a',
							colorLight: '#ffffff',
							correctLevel: window.QRCode.CorrectLevel.M
						});
					}
				}

				startPollingActivation(data.pey_reference, data.expires_at);
			},
			function (err) {
				if (startCloudBtn) startCloudBtn.disabled = false;
				if (reissueBtn) reissueBtn.disabled = false;
				showFeedback(err, true);
			}
		);
	}

	if (startCloudBtn) {
		startCloudBtn.addEventListener('click', startCloudSubscription);
	}

	if (reissueBtn) {
		reissueBtn.addEventListener('click', startCloudSubscription);
	}

	if (backBtn) {
		backBtn.addEventListener('click', function () {
			stopTimers();
			showFeedback('', false);
			if (startCloudBtn) startCloudBtn.disabled = false;
			showStep(1);
		});
	}

	if (finishBtn) {
		finishBtn.addEventListener('click', function () {
			var peyKey = document.getElementById('pp-wiz-pey-key').value.trim();
			finishBtn.disabled = true;
			showFeedback('Activando PulsoPay en WooCommerce...', false);
			postAjax(
				'pulsopay_wizard_save_pey',
				{ pey_api_key: peyKey },
				function () {
					showFeedback('¡Listo! Redirigiendo a tus ajustes de WooCommerce...', false);
					setTimeout(function () {
						window.location.href = cfg.settingsUrl;
					}, 900);
				},
				function (err) {
					finishBtn.disabled = false;
					showFeedback(err, true);
				}
			);
		});
	}
})();
