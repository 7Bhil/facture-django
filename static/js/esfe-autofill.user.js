// ==UserScript==
// @name         AGL Facturation — Remplissage auto e-SFE (Alt+R)
// @namespace    https://aglgroup.com/facturation
// @version      1.3.0
// @description  Remplit automatiquement le formulaire e-SFE (sygmef.impots.bj) depuis une facture copiée dans django_facture via Alt+R ou bouton flottant. Compatible Brave, Chrome, Edge et Firefox.
// @match        *://*.impots.bj/*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

(function () {
    'use strict';

    function showToast(message, isError) {
        const existing = document.getElementById('agl-esfe-toast');
        if (existing) existing.remove();

        const toast = document.createElement('div');
        toast.id = 'agl-esfe-toast';
        toast.textContent = message;
        Object.assign(toast.style, {
            position: 'fixed',
            bottom: '20px',
            right: '20px',
            zIndex: '999999',
            padding: '12px 18px',
            borderRadius: '8px',
            fontFamily: 'system-ui, -apple-system, sans-serif',
            fontSize: '13px',
            fontWeight: '600',
            color: '#ffffff',
            backgroundColor: isError ? '#dc2626' : '#0284c7',
            boxShadow: '0 10px 25px rgba(0, 0, 0, 0.25)',
            transition: 'opacity 0.25s ease',
            opacity: '1',
        });

        document.body.appendChild(toast);
        setTimeout(() => {
            toast.style.opacity = '0';
            setTimeout(() => toast.remove(), 260);
        }, 3500);
    }

    async function fillEsfeFromClipboard() {
        try {
            let raw = '';
            try {
                raw = await navigator.clipboard.readText();
            } catch (_) {
                raw = prompt('Le navigateur bloque la lecture auto du presse-papiers. Faites Ctrl+V ici puis OK :') || '';
            }

            if (!raw) return;

            let data;
            try {
                data = JSON.parse(raw);
            } catch (_) {
                showToast("Le presse-papiers ne contient pas une facture AGL valide (utilisez 'Copier pour e-SFE').", true);
                return;
            }

            if (!data || !data.__esfe__) {
                showToast("Copiez d'abord une facture depuis django_facture (bouton Copier pour e-SFE).", true);
                return;
            }

            const ng = window.angular || (typeof unsafeWindow !== 'undefined' && unsafeWindow.angular);
            const el = document.querySelector('[ng-controller="SimulatorController"]');
            if (!el || !ng) {
                showToast("Ouvrez l'écran d'édition de facture e-SFE avant d'appuyer sur Alt+R.", true);
                return;
            }

            const scope = ng.element(el).scope();
            if (!scope.selectedInvoiceType) {
                scope.newInvoice(data.type || 'FV');
            }

            scope.client = {
                name: (data.client && data.client.name) || '',
                tin: (data.client && data.client.tin) || '',
                address: (data.client && data.client.address) || '',
                contact: (data.client && data.client.contact) || '',
            };

            const comments = Array.isArray(data.comments) ? data.comments : [];
            scope.comments = [comments[0] || null, comments[1] || null, comments[2] || null];

            scope.items = (data.items || []).map((it, i) => ({
                name: it.name,
                price: it.price,
                quantity: it.quantity || 1,
                taxGroupLabel: it.taxGroup || 'B',
                amount: it.amount,
                taxable: it.taxable,
                tax: it.tax,
                specificTax: 0,
                ordinalNumber: i + 1,
            }));

            if (scope.payment && scope.payment[0] && data.paymentType) {
                scope.payment[0].name = data.paymentType;
            }

            scope.updateTotals();
            scope.$apply();

            showToast('Facture e-SFE remplie automatiquement (' + scope.items.length + ' ligne(s)).', false);
        } catch (err) {
            showToast('Erreur remplissage e-SFE : ' + err.message, true);
        }
    }

    function mountFloatingButton() {
        if (document.getElementById('agl-esfe-fab')) return;
        const btn = document.createElement('button');
        btn.id = 'agl-esfe-fab';
        btn.type = 'button';
        btn.textContent = '⚡ Remplir e-SFE (Alt+R)';
        Object.assign(btn.style, {
            position: 'fixed',
            bottom: '16px',
            right: '16px',
            zIndex: '999998',
            padding: '10px 14px',
            borderRadius: '10px',
            border: 'none',
            cursor: 'pointer',
            fontFamily: 'system-ui, -apple-system, sans-serif',
            fontSize: '12px',
            fontWeight: '700',
            color: '#ffffff',
            backgroundColor: '#0284c7',
            boxShadow: '0 6px 18px rgba(2, 132, 199, 0.35)',
        });
        btn.addEventListener('click', fillEsfeFromClipboard);
        document.body.appendChild(btn);
    }

    if (document.body) {
        mountFloatingButton();
    } else {
        window.addEventListener('DOMContentLoaded', mountFloatingButton);
    }

    window.addEventListener('keydown', (e) => {
        if (e.altKey && !e.shiftKey && !e.ctrlKey && !e.metaKey && (e.code === 'KeyR' || (e.key && e.key.toLowerCase() === 'r'))) {
            e.preventDefault();
            e.stopPropagation();
            fillEsfeFromClipboard();
        }
    }, true);
})();
