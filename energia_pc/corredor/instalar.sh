#!/bin/sh
# Instala o Medidor de Energia como servico (sobe sozinho no boot).
# Uso: sudo sh instalar.sh            |  sudo sh instalar.sh --remover
set -e
cd "$(dirname "$0")"
if [ "$1" = "--remover" ]; then
    systemctl disable --now medidor-energia 2>/dev/null || true
    rm -f /etc/systemd/system/medidor-energia.service
    systemctl daemon-reload
    echo "Medidor removido (dados mantidos em /var/lib/medidor-energia)."
    exit 0
fi
install -d /opt/medidor-energia
install -m 644 medidor_energia.py config.json /opt/medidor-energia/
install -m 644 medidor-energia.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now medidor-energia
systemctl restart medidor-energia
echo "Medidor de Energia instalado e rodando."
