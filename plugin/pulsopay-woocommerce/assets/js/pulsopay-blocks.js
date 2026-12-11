(function () {
	'use strict';

	if (!window.wc || !window.wc.wcBlocksRegistry || !window.wc.wcSettings || !window.wp || !window.wp.element) {
		return;
	}

	var registerPaymentMethod = window.wc.wcBlocksRegistry.registerPaymentMethod;
	var getSetting = window.wc.wcSettings.getSetting;
	var createElement = window.wp.element.createElement;
	var useState = window.wp.element.useState;
	var useEffect = window.wp.element.useEffect;
	var decodeEntities = (window.wp.htmlEntities && window.wp.htmlEntities.decodeEntities)
		? window.wp.htmlEntities.decodeEntities
		: function (str) { return str; };

	var settings = getSetting('pulsopay_codi_data', {});
	var label = decodeEntities(settings.title || 'Pago con CoDi® (Sin comisiones)');
	var description = decodeEntities(settings.description || '');
	var enableQr = settings.enableQr !== false;
	var enablePush = settings.enablePush !== false;

	function LabelWithIcon() {
		return createElement(
			'span',
			{ style: { display: 'inline-flex', alignItems: 'center', gap: '8px' } },
			settings.icon
				? createElement('img', {
					src: settings.icon,
					alt: label,
					width: 24,
					height: 24,
					style: { width: '24px', height: '24px', borderRadius: '6px' }
				})
				: null,
			createElement('span', null, label)
		);
	}

	function PulsoPayContent(props) {
		var defaultMode = enableQr ? 'qr' : 'push';
		var modeState = useState(defaultMode);
		var mode = modeState[0];
		var setMode = modeState[1];

		var phoneState = useState('');
		var phone = phoneState[0];
		var setPhone = phoneState[1];

		var emitResponse = props.emitResponse;
		var eventRegistration = props.eventRegistration;
		var onPaymentSetup = eventRegistration && eventRegistration.onPaymentSetup;

		useEffect(function () {
			if (!onPaymentSetup) {
				return undefined;
			}
			var unsubscribe = onPaymentSetup(function () {
				var cleanPhone = phone.replace(/\D+/g, '');
				if (mode === 'push' && cleanPhone.length !== 10) {
					return {
						type: emitResponse.responseTypes.ERROR,
						message: 'Ingresa un número celular válido de 10 dígitos para recibir la notificación CoDi® Push.'
					};
				}
				return {
					type: emitResponse.responseTypes.SUCCESS,
					meta: {
						paymentMethodData: {
							pulsopay_mode: mode,
							pulsopay_phone: cleanPhone
						}
					}
				};
			});
			return unsubscribe;
		}, [onPaymentSetup, mode, phone, emitResponse]);

		return createElement(
			'div',
			{ className: 'pulsopay-blocks-fields' },
			description ? createElement('p', { style: { marginBottom: '10px' } }, description) : null,
			(enableQr && enablePush)
				? createElement(
					'div',
					{ style: { marginBottom: '10px' } },
					createElement(
						'label',
						{ style: { display: 'block', marginBottom: '6px', cursor: 'pointer' } },
						createElement('input', {
							type: 'radio',
							name: 'pulsopay_blocks_mode',
							value: 'qr',
							checked: mode === 'qr',
							onChange: function () { setMode('qr'); },
							style: { marginRight: '8px' }
						}),
						'Código QR / Deep Link bancario'
					),
					createElement(
						'label',
						{ style: { display: 'block', cursor: 'pointer' } },
						createElement('input', {
							type: 'radio',
							name: 'pulsopay_blocks_mode',
							value: 'push',
							checked: mode === 'push',
							onChange: function () { setMode('push'); },
							style: { marginRight: '8px' }
						}),
						'Notificación Push a mi celular (10 dígitos)'
					)
				)
				: null,
			(enablePush && mode === 'push')
				? createElement(
					'div',
					{ style: { marginTop: '8px' } },
					createElement(
						'label',
						{
							htmlFor: 'pulsopay-blocks-phone',
							style: { display: 'block', marginBottom: '4px', fontWeight: '600' }
						},
						'Número celular (10 dígitos) *'
					),
					createElement('input', {
						id: 'pulsopay-blocks-phone',
						type: 'tel',
						inputMode: 'numeric',
						maxLength: 10,
						placeholder: '5512345678',
						value: phone,
						onChange: function (e) { setPhone(e.target.value); },
						style: {
							width: '100%',
							boxSizing: 'border-box',
							padding: '10px 12px',
							border: '1px solid #8c8f94',
							borderRadius: '4px'
						}
					})
				)
				: null
		);
	}

	registerPaymentMethod({
		name: 'pulsopay_codi',
		label: createElement(LabelWithIcon, null),
		content: createElement(PulsoPayContent, null),
		edit: createElement(PulsoPayContent, null),
		canMakePayment: function () { return true; },
		ariaLabel: label,
		supports: {
			features: settings.supports || ['products']
		}
	});
})();
