# Coleta viva .166 — rodin (POCO X7 Pro)

> Documento auto-atualizado pelo agente coletor no aparelho/.166.
> Regras: somente leitura. Zero flash, zero reboot, zero escrita em partição/UFS,
> zero `fastboot reboot recovery` (pode brickar — NUNCA), zero playback DL0/FS19xx.
> Número não medido = "não coletado". Sem segredos, tokens, MACs, IPs pessoais, caminhos privados.
> A cada coleta: atualizar o cabeçalho, a tabela e acrescentar uma entrada no histórico (não apagar as anteriores).
> Este arquivo vive no repo do kernel 6.6: após cada atualização, commitar e dar push nesse repo (o agente coletor tem esse acesso). Commit atômico em pt-BR minúsculas, ex.: `docs(coleta): atualiza coleta viva .166`.

## Cabeçalho da última coleta
- Data/hora: 2026-12-26 19:26:29–19:29:44 BRT, leitura SSH; instantâneos de subsistemas 19:27:03 e 19:29:02; logs 19:27:55 e 19:29:14.
- Kernel: `Linux rodin-arch 6.6.166-android15-8-maybe-dirty-rodin-arch1` (aarch64; uname -a confirma #1 SMP PREEMPT). Slot `_a` confirmado no bootconfig; boot_id prefixo `4f44539a` igual à coleta 18:01; uptime 13067.42 → 13186.95 s.
- Coletado por: DeiVão, SSH root, exclusivamente leitura nesta coleta. Sem flash, reboot, troca de slot, escrita bruta em UFS/partição, fastboot/recovery, playback, carga rápida, modprobe ou mudança de serviço.
- Bateria: 34% / 3.805 V / 39.8 °C / 129 ciclos → 34% / 3.803 V / 39.7 °C / 129 ciclos; campo health não coletado (ausente). Usb status Discharging. Outros agentes/sistema vivo podem executar ações fora desta coleta; não atribuir mudanças a ela.
- Gesto físico: dono confirmou os 10 toques na janela sinalizada (sem simulação).

## Subsistemas — estado atual
| Subsistema | Estado (funciona/parcial/falha) | Evidência (antes → depois) | Horário |
|---|---|---|---|
| Boot / systemd | funciona | `uname -r` .166; slot `_a`, boot `4f44539a` idem; uptime 13067,42 → 13186,95 s; `systemctl is-system-running`: running → running; failed units 0 → 0; `rodin-umbriel-autologin` active → active. | 19:27:03 → 19:29:02 BRT |
| Touch / Goodix | falha física confirmada | IRQ 36 `xiaomi_tpgoodix_ts`, repouso 226780 → 226810 em 60,069 s (+30, 0,499/s), 0 eventos; 10 toques humanos confirmados: 226829 → 226849 em 40,061 s (+20, 0,499/s), 0 eventos evdev, 0 down/up. `/dev/input/event2` identidade `goodix_ts`, leitura O_RDONLY, sem grab, sem erro. Log `HDRDBG zero-header backoff: irq off 2000 ms (streak 4873)`. | repouso 19:26:29–19:27:29; toques 19:28:08–19:28:48 BRT |
| Display / DSI / VKMS | funciona (estado consultado) | DSI-1 connected/enabled → igual, `modes` 1220x2712 (3 entradas); LED `lcd-backlight/brightness` 1638/16383 (10,0%) → igual; `vkms` presente → presente, card1-Virtual-1 connected/enabled; resolução do output virtual anunciada 1024x768 e modos adicionais, modo efetivo não coletado. Brilho óptico não medido. | 19:27:03 → 19:29:02 BRT |
| Wi-Fi | funciona (link/DHCP) | `wlan0` operstate up/carrier 1 → up/1; `iw dev wlan0 link` associado yes → yes, sinal -48 → -54 dBm; 1 IPv4 e 2 IPv6 → iguais (endereços omitidos), rota default via wlan0 proto dhcp → igual, dhcpcd/wpa_supplicant ativos. Internet/latência não coletadas nesta rodada. | 19:27:03 → 19:29:02 BRT |
| Bluetooth | parcial | `bluetoothctl show`: Powered yes → yes; paired devices 0 → 0, connected devices 0 → 0; rfkill soft/hard unblocked → igual. Nenhum pareamento ou tráfego iniciado. | 19:27:03 → 19:29:02 BRT |
| USB | funciona (link) | `usb0` up/carrier 1/MTU 1500 → igual; ECM function 1 → 1; UDC configured / current_speed high-speed → igual (480 Mbps nominal do link USB 2.0, throughput não medido). | 19:27:03 → 19:29:02 BRT |
| UFS / armazenamento | funciona nesta amostra | `findmnt -n -o SOURCE,FSTYPE,OPTIONS /`: /dev/sdc94 ext4 rw,noatime,errors=remount-ro → igual; `df -P /`: 95536548 KiB total, usado 9280984 → 9280988 KiB, 11% → 11%. Nenhuma escrita iniciada pela coleta; variação normal do sistema vivo não é atribuída ao coletor; não prova ausência de escrita de terceiros. 0 correspondências UFS/EXT4/I/O error nos trechos consultados, cobertura parcial. | 19:27:03 → 19:29:02 BRT |
| Bateria / charger | parcial | `bms`: 34% / 3.805 V / 39.8 °C / 129 ciclos → 34% / 3.803 V / 39.7 °C / 129 ciclos, corrente bruta 94000 → 98000 µA; `mt6363-battery-ro/voltage_now` 3790000 → 3788000 µV; usb online=1/status Discharging → igual; health não coletado; charger master/slave online=1 → igual, sem acionar carga. Erros recorrentes abaixo. | 19:27:03 → 19:29:02 BRT |
| Térmica | funciona (leitura) | 53 zonas → 53; `soc_max/temp` 50,399 → 50,511 °C; `bms/temp` 39,8 → 39,7 °C; apu-a0/gpu0–2 sentinelas < -100000 m°C → iguais (não interpretar como temperatura física). | 19:27:03 → 19:29:02 BRT |
| GPU | presente; frequência lida | `/dev/mali0` presente → presente; `13000000.mali/cur_freq` 26000000 → 26000000 Hz (26 MHz reportado), min_freq 260 MHz, max_freq 1300 MHz, governor dummy → iguais. Não inferir clocks físicos/FPS ou aceleração atual só pelo nó. | 19:27:03 → 19:29:02 BRT |
| Sensores / SCP / IIO | parcial | SCP com driver `scp` bound → bound; hf_manager presente → presente; 4 IIO ADCs → 4 (MT6368, MT6375 AUXADC, MT6363, MT6375 ADC), atributos accel/gyro 0/0 → 0/0. Nenhuma ativação de sensor, evento/accuracy não coletados. | 19:27:03 → 19:29:02 BRT |
| Áudio | parcial | `pactl list short sinks` RC0 → RC0, único `auto_null` SUSPENDED, PipeWire, 2 canais 48 kHz → igual; placa ALSA mt6899-mt6368 presente → igual. Sink hardware ausente; sem playback, nenhum DL0/FS19xx. | 19:27:03 → 19:29:02 BRT |
| Modem | falha/off | 51 nós ccci → 51; 21 ccmni operstate down → 21 down. Log recorrente exato: `port ccci_0_200 read data fail when md_state = 0`. Sem ativação/modem reset. | 19:27:03 → 19:29:02 BRT |
| Câmera | não testada; nó de captura ausente | video0 `mtk-mml-m2m:m2m` → igual; media nodes 0 → 0; MML não é câmera; nenhum erro categorizado no trecho disponível, captura/erro de captura não coletados. | 19:27:03 → 19:29:02 BRT |
| Fingerprint | ausente sem driver | 2 platform devices fingerprint sem driver → 2 sem driver, nós /dev por padrões fingerprint/goodix_fp/fp_device 0 → 0; sem leitura biométrica; erro específico não coletado. | 19:27:03 → 19:29:02 BRT |
| NFC | parcial; nova presença | `/dev/nq-nci` presente → presente (18:01 não registrado), às 19:29:44 `stat` 1f7:0 modo 660 (major decimal 503), nome I2C nq-nci, driver qcom,nq-nci bound. Sem abrir nó, RF ou leitura de tag; erro específico não coletado. | 19:27:03 → 19:29:02 BRT |
| pstore | presente; histórico antigo | `/sys/fs/pstore/console-ramoops-0` 209130 B → 209130 B, conteúdo lido sem apagar. Excertos abaixo; origem .143, não panic atual do .166. | 19:27:55 → 19:29:14 BRT |
| Dmesg / journal | parcial (janela rotativa) | Classes recorrentes; nenhuma nova classe detectada no filtro, não equivale a ausência de erro fora dele. Cobertura e contagens por categoria abaixo. | 19:27:55 → 19:29:14 BRT |

## Recibos de touch (linhas reais)
- 19:26:29 BRT: `36: 226780 0 0 0 0 0 0 0 mtk-eint 9 Edge xiaomi_tpgoodix_ts`.
- 19:27:29 BRT: `36: 226810 0 0 0 0 0 0 0 mtk-eint 9 Edge xiaomi_tpgoodix_ts`; 60,069 s, zero eventos de goodix_ts.
- 19:28:08 BRT: `36: 226829 0 0 0 0 0 0 0 mtk-eint 9 Edge xiaomi_tpgoodix_ts`; sinal verde, dono confirma 10 toques.
- 19:28:48 BRT: `36: 226849 0 0 0 0 0 0 0 mtk-eint 9 Edge xiaomi_tpgoodix_ts`; 40,061 s, zero eventos, zero ABS_MT_TRACKING_ID down/up, sem erro de leitura.
- Taxas 0,499/s → 0,499/s, sem resposta correlacionada aos gestos; a proteção backoff continua ativa, não concluir causa-raiz apenas do contador. Nenhuma intervenção no driver.

## Logs novos desde 18:01 BRT — cobertura e comparação
- Recibos `dmesg` e `journalctl -k -b --since "2026-12-26 18:01:00"` somente leitura, filtros por categorias e excertos sem identificadores. Anel dmesg primeiro timestamp 12085,925 → 12168,429 s; último 13120,176 → 13199,121 s; 31262 → 31290 linhas. O recorte desde 18:01 é incompleto: journal retido começa em 10305,148 s em ambos (o início pedido foi rotacionado); último timestamp 13122,532 → 13201,108 s, 84726 → 87175 linhas. Contagens abaixo representam a **janela retida**, não um total completo desde 18:01. Sem novo panic/Oops/bloqueio UFS/EXT4/I/O error nem erro específico câmera/fingerprint/NFC/ASoC nos filtros da janela; não confundir com PASS físico.
| Categoria | Journal 19:27:55 → 19:29:14 | Último monotônico (s) e excerto |
|---|---:|---|
| et7480 | 918 → 943 | 13199.332: `can't find et7480 charger` |
| batt_psy | 1568 → 1616 | 13198.564: `failed to get battery psy` |
| ccci_md0 | 2751 → 2828 | 13200.996: `port ccci_0_200 read data fail when md_state = 0` |
| goodix_backoff | 1397 → 1436 | 13199.908: `HDRDBG zero-header backoff: irq off 2000 ms (streak 4873)` |
| primary_charger | 46 → 48 | 13196.261: `can't find primary charger` |
| reg_base | 828 → 852 | 13198.424: `reg_base error [HEX OMITIDO]` |
| fg_checksum | 91 → 94 | 13190.128: `failed to checksum` |
| fg_mixdata | 91 → 94 | 13190.128: `failed to get FG_MAC_CMD_MIXDATA1` |
| vbus_fail | 3 → 6 | 13186.960: `get vbus failed: -1` |
| ibus_fail | 1 → 2 | 13186.960: `get ibus failed: -95` |

## Pstore — conteúdo relevante preservado
- Origem: `/sys/fs/pstore/console-ramoops-0`, 209130 B nas duas leituras. SHA256 observado 19:29:44: `43482c59bddec79066db65e308365134c99e4af18f683f017b0e812fcec6a821`. Não foi apagado, truncado ou regravado.
- Excertos selecionados, sem publicar o log bruto:
  - `Linux version 6.6.143-android15-8-g5e5160e62998-dirty-4k`
  - `Kernel panic - not syncing: Attempted to kill init! exitcode=0x00007f00`
  - `Call trace:` (presente; endereços/detalhes não publicados).
- Trata-se do registro histórico do kernel .143, **não** confirmação de panic do boot .166 atual.

## Hashes / lacunas
- Hash de init_boot/boot, dtbo, vbmeta e leitura bruta de partição: **não coletado** (fora do pedido). Build-ID e ABI de módulos não revalidados.
- Gesto com dez toques medido, porém nenhum evento; sem simulação. Gesto fora da janela não medido.
- Sem teste de carga, playback, pareamento BT, SIM, NFC RF, câmera, fingerprint, sensorhub ativo, throughput USB, internet ou persistência pós-reboot. Dados ausentes = não coletado; nenhuma issue fechada nem aumento de placar de HW por esta coleta.
- Logs do início das 18:01 não disponíveis por rotação; excertos de pstore registram somente o conteúdo relevante, origem mantida intacta. Estado da bateria não certifica proteções/fast-charge.

## Medição complementar — idle, tela ligada e cabo retirado pelo dono

- 19:34:39–19:35:39 BRT, 60,07 s, 31 amostras a cada 2 s; mesmo boot `4f44539a`, wallpaper estático, sem alteração de brilho (1638/16383), SOC 33% → 33%. Dono confirmou remoção física do cabo; SSH direto pela WLAN validado após desconexão (rota PC Ethernet, endereço local SSH corresponde a wlan0, endereços omitidos). **Atenção:** `usb/online=1`, USB status `Discharging` e `usb0/carrier=1` permaneceram iguais em todas as amostras; possível estado de driver desatualizado, não prova presença de alimentação. Sem medidor externo, consumo estimado exclusivamente pelo gauge.
- `bms/current_now`: 528000–548000 µA, média **534129 µA** (534,1 mA); `voltage_now`: 3,788–3,793 V, média **3,7915 V**. Média instantânea de V×I = **2,025 W reportados**; sinal conforme gauge/status, não medição calibrada nem autonomia. Temperatura pack média 39,66 °C (39,6–39,7), soc_max média 49,14 °C (48,61–54,77). Mali `cur_freq` 26 MHz em 31/31; utilização GPU não coletada. Nenhuma animação foi ativada.
- `/proc/stat` delta: CPU ocupada 0,73% agregada (8 CPUs), iowait 0,01%; principais processos (% de um único núcleo durante a janela): tailscaled 0,58%, busybox 0,47%, systemd 0,42%, noctalia 0,33%, systemd-journal 0,32%. Sem processo de alta CPU nesta amostra.
- `cpuidle` delta: WFI **47752 usos / 475122319 µs agregados**; cpuoff-l/m/b, clusteroff-l/m/b, mcusysoff-l/m/b, system-vcore e s2idle: **0 usos / 0 µs**. Reforça [#517](https://github.com/Deivisan/arch-linux-rodin/issues/517); não inferir contribuição em watts.
- Consulta adicional ao fim: `loadavg` 4,01/4,12/4,09; quatro threads em D (ccci_poll, charger_thread, cmdq_buffer_usage, mddp_rx), coerente com [#605](https://github.com/Deivisan/arch-linux-rodin/issues/605). Load average não é porcentagem CPU. Frequências pontuais policy0 1,4 GHz, policy4 1,8 GHz e policy7 1,8 GHz; governor schedutil. O max de 3,25 GHz da [#610](https://github.com/Deivisan/arch-linux-rodin/issues/610) não estava reproduzido nessa leitura; não fechar issue por amostra isolada.
- Próxima comparação: estático → animação silenciosa → estático, mesma sessão, brilho, refresh e rede; janela mais longa, medir corrente/tensão/temperatura e GPU. Noctalia 5.8 catálogo oficial mpvpaper 1.2.2 desativado; mpv/mpvpaper ausentes. **Não instalado nem testado** nesta medição.

## Histórico de coletas
<!-- Mais recente no topo. Formato: data/hora — o que mudou desde a coleta anterior -->
- 2026-12-26 19:34–19:37 BRT — idle com tela e fundo estático, cabo retirado pelo dono, SSH WLAN confirmado. Gauge 534,1 mA / 3,7915 V / 2,025 W reportados; SOC 33% estável; CPU ocupada 0,73% agregada, apenas WFI, quatro threads em D. Indicadores USB online/carrier persistiram; sem medidor externo. Sem animação nem intervenção elétrica.
- 2026-12-26 19:26–19:29 BRT — DeiVão, somente leitura .166, mesmo boot A 4f44539a. Bateria 34%/3,805→3,803 V/39,8→39,7 °C/129 ciclos; 0 failed; DSI/VKMS e brilho 10% estáveis, WLAN associado com DHCP, BT ligado e 0 pareados, ECM high-speed, ext4 RW 11%, 53 zonas, soc_max 50,399→50,511 °C, Mali 26 MHz reportados, SCP bound/4 IIO ADCs, auto_null único, modem md_state=0, touch IRQ 0,499/s nos dois intervalos e 0 evdev apesar de 10 toques humanos confirmados. NFC nq-nci agora presente e driver I2C vinculado; sem afirmar NFC funcional. Pstore .143 histórico preservado; cobertura de log parcial por rotação. Nenhuma intervenção de HW.
- 2026-12-26 18:01–18:03 BRT — coleta viva .166 (primeira entrada desta série no arquivo; template ainda vazio). Boot A `_a`, kernel 6.6.166-…-rodin-arch1, uptime 2h11, systemd `running`/0 failed, 217 módulos. Medido: DSI-1 1220x2712 + brilho 1638/16383 (10 %); umbriel 1.1.0 + noctalia v5.8.0; wlan0/usb0/tailscale0 UP (IPs omitidos); root ext4 `/dev/sdc94` 11 % usado; bateria 35 %/3,81 V/40,4 °C/129 ciclos; 53 zonas térmicas (soc_max 52,96 °C, CPU 50–53 °C, gpu -274000); cpuidle: só WFI (8.033.386) e **todos os estados profundos com 0 usos**; touch goodix: IRQ 0,50/s, 0 eventos em 8 s, backoff zero-header streak 2272 (495 linhas), 01a ativo/01b aberta; PipeWire 1.6.12 só `auto_null` (alsa_card presente, RTKit ausente); modem `md_state=0` (ccmni down); câmera/fingerprint/NFC sem nó funcional; dmesg/journal rotacionados pelo flood wlan+XMCHG+HDRDBG+ccci; pstore e hashes de partição inacessíveis como rodin. Lacunas e proveniência registradas acima.

<details>
<summary>Detalhes da coleta anterior (18:01–18:03 BRT; arquivo histórico, não estado atual)</summary>

## Cabeçalho da última coleta
- Data/hora: 2026-12-26 18:01–18:03 BRT (coleta incremental, somente leitura; comandos resumidos nesta entrada)
- Kernel (`uname -a`): `Linux rodin-arch 6.6.166-android15-8-maybe-dirty-rodin-arch1 #1 SMP PREEMPT Thu Jan 1 00:00:00 UTC 1970 aarch64 GNU/Linux`
- Slot atual: `_a` (`/proc/bootconfig`: `androidboot.slot_suffix = "_a"`, `dtbo_idx = "0"`, `verifiedbootstate = "orange"`, `device_state = "unlocked"`, `veritymode = "enforcing"`)
- Coletado por: Larry (UID 1001 `rodin`; sem root; nada alterado)
- Bateria: 35 % · 3,81 V (`bms voltage_now=3810000`; `mt6363-battery-ro voltage_now=3787000` → 3,787 V) · 40,4 °C (`bms temp=404`) · saúde: **não coletado** (sem arquivo `health` no sysfs); `cycle_count=129`; `current_now=48000` µA (48 mA, descarga); `usb online=1`/`status=Discharging`; `mtk-master-charger online=1`, `mtk-slave-charger online=1`
- Boot/uptime: boot em 2026-12-26 15:49:15 (local), uptime 2h11m, `boot_id` prefixo `4f44539a`, load 4,11/4,22/4,18 (18:01) → 4,45/4,38/4,25 (18:03), 8 CPUs (0–7)

## Subsistemas — estado atual
| Subsistema | Estado (funciona/parcial/falha) | Evidência (log/número) | Desde quando |
|---|---|---|---|
| boot/systemd | funciona | `systemctl is-system-running` = `running`; `--failed` = 0 units; systemd `262.3-1`; 23 serviços `running` (sshd, systemd-networkd, systemd-resolved, systemd-timesyncd, dbus-broker, polkit, seatd, bluetooth, dhcpcd@wlan0, wpa_supplicant@wlan0, getty@tty1, rodin-ssh-user, rodin-acm-trace, rodin-stpbt-vhci, rodin-umbriel-autologin, rodin-umbriel-brightness, tailscaled, upower, user@1001, journald, logind, udevd, userdbd); 217 módulos em `lsmod` | boot 15:49:15 |
| display/DSI | funciona | `card0-DSI-1`: `connected`/`enabled`, modo `1220x2712` (3× no sysfs); `card0-DP-1` disconnected; `card1-Virtual-1` (DRM virtual) connected 1024x768; brilho `leds/lcd-backlight` = 1638/16383 (10,0 %) e `/run/user/1001/rodin-brightness.level` = 1638; DRM driver `mediatek-drm` (`dispsys-config@14000000`); sessões logind user rodin (1/2/23/24/25), UID 1001 em `seat`,`video`,`render`,`input`,`audio`; umbriel `1.1.0 (612abd99c771)` PID 3164, noctalia `v5.8.0 (102ad37c506c-dirty)` PID 3188, start-umbriel PID 3046; sem `/sys/class/backlight/*` (brilho só por LED) | boot 15:49 |
| touch | falha | Módulos carregados: `spi_mt65xx` (usado 0), `xiaomi_touch_rodin` (usado 1), `goodix_core_rodin` (usado 0); DT platform `goodix_ts.0` + `odm:xiaomi_touch` + `11011800.spi1`; IRQ 36 `xiaomi_tpgoodix_ts` = 224255 (GICv3 785 `11011800.spi1` = 224280) em 18:02; delta medido 10 s = **+5 IRQ = 0,50/s**; dmesg: `HDRDBG zero-header backoff: irq off 2000 ms (streak 2272)`, 493–495 linhas no anel atual (janela rotativa); `/dev/input/event2` = `goodix_ts` (também event0 `mtk-pmic-keys`, event1 `mt6899-mt6368 Headset Jack`); leitura passiva 8 s de event2 = **0 eventos**; `/dev/xiaomi-touch` + `xiaomi-touch-knock` + `gtp_tools` presentes; `GTP-ERR goodix_ts_reg_rw_show address(0x0) and length(0) can't be null` (1×, 17:51); `MI_TP-ERR param buffer is empty` (1×). Relatado pelo dono (não medido aqui): módulo 01a com backoff, causa raiz 01b aberta | módulos carregados manualmente antes desta coleta (horário exato não coletado) |
| wifi/bt | parcial | `wlan0` UP, operstate up, carrier 1, IPv4 privado + IPv6 (omitidos), dhcpcd@wlan0 + wpa_supplicant@wlan0 + `iw phy0` com wlan0 managed e p2p0/p2p1 down; `rfkill`: phy0 WLAN soft/hard no, hci0 BT soft/hard no; rota default via wlan0 dhcp metric 3037 (e via usb0 estática); `hci0` em `/sys/class/bluetooth` + `bluetooth.service` running; tráfego real no dmesg (wlan link quality, ARP, RX/TX). BT: pareamento/uso **não testado**. 21 `ccmni*` down | boot 15:49 |
| usb | funciona | `usb0` UP `192.0.2.1/30`, operstate up, carrier 1; rota default via usb0 proto static; DT `soc/usb0@11201000/xhci0@11200000` okay + `usb-dp-selector@10005600` okay; cmdline `usb2jtag_mode=0` | boot 15:49 |
| ufs/armazenamento | funciona | `/dev/sdc` 492,7 G (UFS `scsi host0`); root `/dev/sdc94` ext4 `rw,noatime,errors=remount-ro`; `df /`: 92 G total, 8,9 G usado, 78 G livre (11 %); zram0 2,0 G swap (0 B usado); memória 10 Gi total, 1,5 Gi usada, 7,8 Gi livre, 9,1 Gi disponível; `by-partlabel` presente: `boot_a→sdc38`, `dtbo_a→sdc41`, `vbmeta_a→sdc10`, `boot_b→sdc71`, `blackbox→sdc91`; `sda`/`sdb` 8 M | boot 15:49 |
| bateria/gauge/charger | parcial | Ver cabeçalho. dmesg recorrente: `[XMCHG_NFG1000B] failed to get batt_psy` / `fg_update failed to get battery psy` (~a cada 2 s), `fg_read_word`/`get_median`/`fg_update_status rsoc=35, raw_soc=3423, vbat=3810, cycle_count=129`; `failed to checksum` + `failed to get FG_MAC_CMD_MIXDATA1` (33×); `can't find primary charger` (16×); `get_vbus failed -1` (17×); `get_ibus failed -95` (5×); `can't find et7480 charger` (324× no anel); `get pe5 fail` (4×); `reg_base error 0000000000000000` offsets 0/1/2/5/6 (288 linhas no total); `charger_init_algo` erro; `bms_slave_connect_error_get 0` | boot 15:49 |
| térmica/LVTS | funciona (leitura) | 53 `thermal_zone*` legíveis: `bms` 40,4 °C; `mtktsAP` 45,17; `mtktsbtsmdpa` 43,73; `mtktsbtsnrpa` 43,25; `quiet_therm` 41,93; `wifi_therm` 43,32; `flash_therm` 43,42; `charger1_therm` 43,42; `ScreenPmic_therm` 44,59; `consys` 46,00; `soc_max` 52,96; `soc-top0..3` 47,8–50,1; `soc-bot0..3` 49,0–52,3; CPU: little 52,4–53,2, medium 50,3–53,0, big 52,9–53,1, DSU 52,1–53,1; PMIC6363 47,0–47,5; PMIC6368 42,5–43,6; `mtk-master/slave/div/hvdiv charger` = 0; `apu-a0` e `gpu0/1/2` = -274000 (inválido/ausente); `cooling_device0` brightness0-clone 200/200, `cooling_device1` wifi-cooler 0/5, `cooling_device2` devfreq-13000000.mali 0/40 | boot 15:49 |
| sensores | parcial | `sensorhub`, `hf_manager`, `scp` carregados (`scp` usado por sensorhub/connscp/elliptic_ultrasound/snd_soc_mtk_scp_ultra); `1c400000.scp` com driver `scp` bound; `/dev/hf_manager` existe mas é `crw------- root root` → **contagem de eventos não coletada** como rodin; IIO: 4 devices (`mt6375@34:adc`, `mt6375@34:auxadc`, `mt6363-auxadc`, `mt6368-auxadc`) — nenhum accel/gyro/mag/ALS; sem `/sys/class/sensorhub`; `/sys/class/misc` inclui `adsp`, `scp`, `scp_chre_manager`, `sspm` | boot 15:49 |
| modem | falha/off | `ccmni0..20` todos DOWN/oper down; dmesg contínuo `port ccci_0_200 read data fail when md_state = 0`; nós `/dev/ccci_*` criados; sem `remoteproc` | boot 15:49 |
| câmera | não testado | DT okay: `sensor0@10` (i2c@11cb1000) + `camera-eeprom0@51`, `sensor1@10` (i2c@11d10000) + `camera-eeprom1@51`, `sensor2@36` (i2c@11b70000) + `camera-eeprom2@50`; porém `/dev` só tem `video0` = `mtk-mml-m2m:m2m` (não é câmera), sem `/dev/media*`; captura não tentada | — |
| fingerprint | falha/ausente | DT `soc/fingerprint` + platform `odm:xiaomi_fingerprint` presentes, sem driver/nó em `/dev`; não testado | — |
| nfc | parcial/ausente | DT `soc/nfc` okay; sem `/dev/nfc*` nem driver nfc em `/sys/bus/platform/drivers`; não testado | — |
| áudio | parcial | PipeWire `1.6.12`, WirePlumber `0.5.21`, pipewire-pulse ativos (user 1001); `pactl`: servidor `PulseAudio (on PipeWire 1.6.12)`, sink padrão `auto_null` (SUSPENDED, float32le 2ch 48000), source `auto_null.monitor`, `alsa_card.platform-sound` presente; ALSA `card0 mt6899-mt6368` com PCMs/compr; `wpctl` avisa `RTKit error: ServiceUnknown` (fallback MaxRealtimePriority=1, MinNiceLevel=0, RTTimeUSecMax=-1); dmesg sem erro de áudio no anel atual; nenhum sink de hardware → só `auto_null`; playback não testado | boot 15:49 |
| gpu | funciona | `Mali-G720 7 cores r0p1 0x0C080700` (`misc/mali0`); devfreq `13000000.mali` cur 26 MHz, governor `dummy`; devfreq `112b0000.ufshci` cur 273 MHz; `mtk-dvfsrc-devfreq` cur 0; DRM `mediatek-drm` + card1 virtual; utilização 3D/FPS **não coletado** | boot 15:49 |
| suspend/idle | falha (deep idle zerado) | cpuidle agregado (8 CPUs): `WFI` usage 8.033.386; `cpuoff-l/m/b`, `clusteroff-l/m/b`, `mcusysoff-l/m/b`, `system-vcore`, `s2idle` = **0 usos** (todos `disable=0`); `/sys/power/state` = `freeze mem disk`; `suspend_stats` não coletado (debugfs root-only) | boot 15:49 |

## DT vivo (valores com proveniência)
- model/compatible: `/proc/device-tree/model` = `MT6899`; `compatible` = `mediatek,MT6899`; `hwversion=2.19.0`, `hwlevel=MP`, `sku=rodin`, `ddr_size=12884901888` (12 GiB), `bootreason=kernel_panic` (herdado do boot anterior), `hwc=GL`, `atm=disabled`
- nós `okay` relevantes: 54 nós `status=okay` e 38 não-okay no DT; principais: `soc/spi1@11011800`, `soc/dsi0@1420a000`, `soc/dsi-te`, `soc/dispsys-config@14000000`, `soc/scp@1c400000`, `soc/nfc`, `soc/usb0@11201000/xhci0@11200000`, `soc/usb-dp-selector@10005600`, `soc/i2c@11f01000/mt6375@34`, `soc/i2c@11e00000/aw882xx_smartpa@34` e `@35`, `gate-ic@11`, `ps5170@28`, `aw21024_led@30`, `ocp81377@63`, `soc/i2c@11cb1000/sensor0@10`+eeprom, `soc/i2c@11d10000/sensor1@10`+eeprom, `soc/i2c@11b70000/sensor2@36`+eeprom, `soc/MD1-SIM1-HOT-PLUG-EINT`; platform devices `goodix_ts.0`, `odm:xiaomi_touch`, `odm:xiaomi_fingerprint`
- rails/regulators (nome, µV, estado): `/sys/class/regulator` = 78 total (47 `enabled`, 29 `disabled`, 2 `unknown`); exemplos medidos: `6_vbuck1` 531250 µV enabled, `6_vbuck3` 950000 µV enabled, `7_vbuck1` 806250 µV enabled, `7_vbuck3` 750000 µV enabled, `8_vbuck1` 975000 µV enabled, `12_vbuck1` 450000 µV disabled; nomes por rail PMIC (mt6363/mt6368) não expostos nesse rótulo — lista completa exige debugfs (root-only, **não coletado**)
- clocks (resumo relevante): debugfs `/sys/kernel/debug/clk` inacessível como rodin (**não coletado**); via cpufreq (`schedutil`): policy0 cur 1,90 GHz (máx 2,1 GHz), policy4 cur 2,40 GHz (máx 3,0 GHz), policy7 cur 3,25 GHz (máx 3,25 GHz); devfreq: mali 26 MHz, ufshci 273 MHz
- reserved-memory: `mblock-1..32+` (ex.: `mblock-2-pstore`, `mblock-3-minirdump`, `mblock-18-framebuffer`, `mblock-22-gz`, `mblock-28-tee-secmem`, `mblock-32-SCP-reserved`), `ccci-dpmaif-cache-memory`, `ccci-dpmaif-nocache-memory`
- CNTFRQ/PSCI/GIC: `psci/method` = `smc`; `interrupt-controller@c400000/compatible` = `arm,gic-v3`; `timer/clock-frequency` bruto = `0x405dc600` (1.079.887.360; valor DT não interpretado aqui; `/proc/device-tree/cpus/timebase-frequency` ausente); cmdline ramoops `mem_address=0x6ec00000`, `mem_size=0x410000`; CPU part `0xd87`, Features incluem sve2/svei8mm/bti/ecv/pauth

## Logs
- dmesg: anel de 4 MiB já rotacionado (linha mais antiga disponível ~6971 s; `journalctl -b -k` começa em ~5171 s; journal do boot ≈ 83,9–85,7 mil linhas kernel em janela rotativa, 88,3 MiB em disco) → mensagens de probe do boot **não estão mais disponíveis**. Erros distintos no trecho atual (contagem, timestamps 6971–7956 s): `reg_base error 0000000000000000` offsets 0/1/2/5/6 (49/98/49/49/49); `failed to get FG_MAC_CMD_MIXDATA1` (33); `get_vbus: get vbus failed: -1` (17); `rtN_polling_error_func flags = 0` (16); `charger_init_algo, *** Error : can't find primary charger ***` (16); `get_ibus: get ibus failed: -95` (5); `get pe5 fail` (4); `get_ibat failed -95` (1); `failed to get slave/master cp charger` (1 cada); `bms_slave_connect_error_get 0`; `*** Error : can't find et7480 charger ***` (recorrente); `[XMCHG_NFG1000B] failed to get batt_psy` / `fg_update failed to get battery psy` (768 linhas de batt_psy, ~1 a cada 2 s, contínuo); `failed to checksum`; `HDRDBG zero-header backoff: irq off 2000 ms (streak 2265→2272)` (~1/s); `port ccci_0_200 read data fail when md_state = 0` (971 linhas, ~1/s); ruído contínuo wlan (`wlanLinkQualityMonitor`, `halDumpMsduReportStats`, `kalPerMonUpdate`, `statsParseARPInfo` — MAC/IP mascarados pelo driver) e DISP (`mi_dsi_panel_read_mipi_reg`, `mtk_ddic_dsi_read_cmd`, ~1/s); `[wdtk] kick watchdog` ~1/3 s (PID 213 `watchdog`; `RuntimeWatchdogUSec=0`; `/dev/watchdog` 10:130 e `/dev/watchdog0` 241:0 root-only; 5 PIDs `busybox` vivos)
- pstore/last_kmsg: `/sys/fs/pstore` = **Permission denied** como rodin (não lido); `/proc/last_kmsg` ausente; módulos `pstore`, `ramoops`, `efi_pstore` carregados; `ramoops.mem_address=0x6ec00000`, `mem_size=0x410000`, `console_size=0x200000`, `pmsg_size=0x200000` no cmdline; `/dev/aed0` e `/dev/aed1` presentes; `bootreason=kernel_panic` no bootconfig (do boot anterior). Conteúdo: **não coletado** (root-only)

## Hashes
- boot_<slot> sha256: **não coletado** — `/dev/disk/by-partlabel/boot_a → sdc38`, sem permissão de leitura para `rodin` (`root:disk 0660`)
- dtbo sha256: **não coletado** — `dtbo_a → sdc41`, sem permissão de leitura
- vbmeta sha256: **não coletado** — `vbmeta_a → sdc10`, sem permissão de leitura

## Issues — recibos
<!-- Um bloco por issue resolvida: número, título, horário, log, número antes/depois, confirmação do dono -->
### Issue #
- Estado: nenhuma issue fechada nesta coleta. Contexto relatado pelo dono (não medido aqui): goodix 01a (backoff) ativo com o módulo carregado manualmente; 01b (causa raiz do não-toque) aberta.
- Recibo: esta coleta (medições acima: 0,50 IRQ/s, 0 eventos em 8 s em `event2`, backoff streak 2272, 0 contatos)

## Lacunas
- O que não deu pra coletar e por quê:
  - Hashes de `boot_a`/`dtbo_a`/`vbmeta_a`: sem permissão de leitura dos block devices como `rodin` (precisa root CLI).
  - `pstore` (`/sys/fs/pstore`), `suspend_stats`/clocks/rails por debugfs (`/sys/kernel/debug`): Permission denied para `rodin`.
  - Eventos de sensorhub (`/dev/hf_manager` é root-only): contagem/accuracy (accel/gyro/mag/ALS) não medida; IIO só expõe ADCs do PMIC.
  - Logs de boot (probe de drivers, painel, goodix, sensorhub, áudio): anel do dmesg (4 MiB) e journal rotacionaram sob flood de wlan/DISP/XMCHG/HDRDBG; primeiras linhas disponíveis em ~5171 s (journal) / ~6971 s (dmesg).
  - Saúde da bateria (`health`/capacidade projetada): campo inexistente no sysfs.
  - GPU (uso 3D, FPS, temperatura real: `gpu0..2` = -274000), câmera, fingerprint, NFC, Bluetooth (pareamento) e áudio (playback real): sem nó/driver exposto ou não testado nesta rodada read-only.
  - Commit/push no repo do kernel 6.6 (regra do topo): **não feito** — esta rodada só podia escrever este arquivo como `rodin`; repo do kernel fica fora do alcance sem root/coordenhação. Fica para o dono/DeiVão commitar (`docs(coleta): atualiza coleta viva .166`).
  - Comparação RTC (`rtc0/since_epoch`=1798318937) × relógio do sistema: não registrada explicitamente.

</details>
