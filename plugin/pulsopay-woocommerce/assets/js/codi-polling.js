(function () {
	'use strict';

	var cfg = window.pulsoPayConfig;
	if (!cfg || !cfg.reference || !cfg.statusEndpoint) {
		return;
	}

	var timerEl = document.getElementById('pulsopay-countdown');
	var statusBadgeEl = document.getElementById('pulsopay-status-badge');
	var statusMsgEl = document.getElementById('pulsopay-status-message');
	var reissueWrapEl = document.getElementById('pulsopay-reissue-wrap');
	var reissueBtnEl = document.getElementById('pulsopay-reissue-btn');
	var demoBtnEl = document.getElementById('pulsopay-demo-btn');
	var qrCanvasEl = document.getElementById('pulsopay-qr-canvas');

	if (qrCanvasEl && cfg.qrData && typeof window.QRCode === 'function') {
		qrCanvasEl.innerHTML = '';
		new window.QRCode(qrCanvasEl, {
			text: cfg.qrData,
			width: 240,
			height: 240,
			colorDark: '#0f172a',
			colorLight: '#ffffff',
			correctLevel: window.QRCode.CorrectLevel.M
		});
	}

	var isFinished = false;
	var pollTimerId = null;
	var countdownTimerId = null;

	function formatSeconds(totalSeconds) {
		var clamped = Math.max(0, Math.floor(totalSeconds));
		var mins = Math.floor(clamped / 60);
		var secs = clamped % 60;
		return (mins < 10 ? '0' : '') + mins + ':' + (secs < 10 ? '0' : '') + secs;
	}

	var STATUS_LABELS = {
		PENDING: 'PENDIENTE',
		PAID: 'PAGADO',
		EXPIRED: 'EXPIRADO',
		ERROR: 'ERROR'
	};

	function setStatus(state, message) {
		if (statusBadgeEl) {
			statusBadgeEl.className = 'pulsopay-badge pulsopay-badge--' + state.toLowerCase();
			statusBadgeEl.textContent = STATUS_LABELS[state] || state;
		}
		if (statusMsgEl && message) {
			statusMsgEl.textContent = message;
		}
	}

	function stopTimers() {
		isFinished = true;
		if (pollTimerId) {
			clearInterval(pollTimerId);
			pollTimerId = null;
		}
		if (countdownTimerId) {
			clearInterval(countdownTimerId);
			countdownTimerId = null;
		}
	}

	function handleExpired() {
		stopTimers();
		if (timerEl) {
			timerEl.textContent = '00:00';
		}
		setStatus('EXPIRED', 'El cobro CoDi® expiró después de 10 minutos.');
		if (reissueWrapEl) {
			reissueWrapEl.style.display = 'block';
		}
		if (demoBtnEl) {
			demoBtnEl.disabled = true;
		}
	}

	function handlePaid() {
		stopTimers();
		setStatus('PAID', '¡Pago CoDi® confirmado! Redirigiendo a tu orden...');
		setTimeout(function () {
			window.location.href = cfg.thankYouUrl;
		}, 800);
	}

	function updateCountdown() {
		if (isFinished || !timerEl) {
			return;
		}
		var nowSeconds = Math.floor(Date.now() / 1000);
		var remaining = cfg.expiresAt - nowSeconds;
		if (remaining <= 0) {
			handleExpired();
			return;
		}
		timerEl.textContent = formatSeconds(remaining);
	}

	function pollStatus() {
		if (isFinished) {
			return;
		}
		fetch(cfg.statusEndpoint, {
			method: 'GET',
			headers: { Accept: 'application/json' },
			cache: 'no-store'
		})
			.then(function (res) {
				if (!res.ok) {
					return null;
				}
				return res.json();
			})
			.then(function (data) {
				if (!data || !data.status) {
					return;
				}
				if (data.status === 'PAID') {
					handlePaid();
				} else if (data.status === 'EXPIRED') {
					handleExpired();
				}
			})
			.catch(function () {
				// Keep polling silently on transient network glitches.
			});
	}

	function postWordPressAjax(action, buttonEl, onSuccess) {
		if (!cfg.ajaxUrl) {
			return;
		}
		if (buttonEl) {
			buttonEl.disabled = true;
		}

		var formData = new FormData();
		formData.append('action', action);
		formData.append('nonce', cfg.nonce);
		formData.append('order_id', String(cfg.orderId));
		formData.append('order_key', cfg.orderKey);

		fetch(cfg.ajaxUrl, {
			method: 'POST',
			credentials: 'same-origin',
			body: formData
		})
			.then(function (res) {
				return res.json();
			})
			.then(function (json) {
				if (json && json.success) {
					onSuccess(json.data || {});
				} else {
					var errMsg = (json && json.data && json.data.message) ? json.data.message : 'Ocurrió un error al procesar la solicitud.';
					setStatus('ERROR', errMsg);
					if (buttonEl) {
						buttonEl.disabled = false;
					}
				}
			})
			.catch(function () {
				setStatus('ERROR', 'No se pudo conectar con el servidor de la tienda.');
				if (buttonEl) {
					buttonEl.disabled = false;
				}
			});
	}

	if (reissueBtnEl) {
		reissueBtnEl.addEventListener('click', function () {
			setStatus('PENDING', 'Generando un nuevo cobro CoDi®...');
			postWordPressAjax('pulsopay_reissue_charge', reissueBtnEl, function () {
				window.location.reload();
			});
		});
	}

	if (demoBtnEl && cfg.demoMode) {
		demoBtnEl.addEventListener('click', function () {
			setStatus('PENDING', 'Simulando pago CoDi®...');
			postWordPressAjax('pulsopay_simulate_payment', demoBtnEl, function () {
				pollStatus();
			});
		});
	}

	updateCountdown();
	countdownTimerId = setInterval(updateCountdown, 1000);
	pollTimerId = setInterval(pollStatus, 3000);
	pollStatus();
})();
