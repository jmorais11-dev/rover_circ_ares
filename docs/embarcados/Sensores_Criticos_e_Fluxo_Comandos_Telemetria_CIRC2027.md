# CIRC 2027 — Sensores Críticos e Fluxo de Comandos/Telemetria

**Equipe ARES · Embarcados** — Responsável: Samuel Lobo
**Status:** rascunho conceitual v0.1 (dez/2026)
**Complementa:** *Arquitetura de Computação, Controle e Segurança do Rover* (Heitor). Este documento usa as mesmas camadas, IPs e faixas de ID CAN-FD definidas lá.

---

## 1. Objetivo

Definir **quais sensores o rover precisa ter obrigatoriamente** e **como comandos e dados circulam** entre a estação base e o rover. O documento serve de base para três grupos:
- **Telecom**, que dimensiona a banda e a latência do enlace;
- **Software**, que define os tópicos ROS 2;
- **Compras**, que levanta a lista de componentes.

**Prioridades usadas nas tabelas:**
- **P1 — Crítico:** sem ele, o rover não opera com segurança ou não cumpre as provas.
- **P2 — Importante:** o rover opera sem ele, mas de forma degradada.
- **P3 — Desejável:** melhora o desempenho ou o diagnóstico.

---

## 2. Sensores críticos

### 2.1 Segurança e energia

| Sensor | O que mede | Nó / Interface | Taxa | Prior. | Se falhar |
|---|---|---|---|---|---|
| Contato auxiliar do contator + estado do Kill Switch | Potência ligada ou cortada | RT-MCU / GPIO | Evento (interrupção) | P1 | O RT-MCU considera a potência **cortada** e avisa a base |
| BMS da bateria LFP | Tensão por célula, corrente, temperatura, SoC | Nó BMS / CAN-FD (0x400–0x43F) | 2 Hz | P1 | O UVLO do próprio BMS protege o pack; a base recebe um alarme |
| Corrente por ramo da PDB (shunt ou Hall) | Consumo dos ramos A–D | RT-MCU / ADC | 10 Hz | P1 | Os fusíveis protegem; o RT-MCU limita a tração e avisa |
| Temperatura da PDB e dos DC-DC (NTC) | Aquecimento da potência | RT-MCU / ADC | 1 Hz | P2 | Alarme e redução de potência |
| Temperatura e umidade interna da E-Box | Ambiente fechado, sem ventoinha | RT-MCU / sensor digital na PCB | 1 Hz | P2 | Alarme; o OBC reduz a carga de processamento |

### 2.2 Locomoção (tração)

| Sensor | O que mede | Nó / Interface | Taxa | Prior. | Se falhar |
|---|---|---|---|---|---|
| Hall/encoder de cada motor (via VESC/ODrive) | Velocidade e posição da roda (odometria) | Nós de tração / CAN-FD (0x100–0x13F) | 50 Hz | P1 | A roda afetada para; a odometria é marcada como inválida |
| Corrente e temperatura de cada driver | Esforço e aquecimento do motor | Nós de tração / CAN-FD | 10 Hz | P1 | O driver limita a corrente localmente; alarme na base |

### 2.3 Navegação e autonomia

| Sensor | O que mede | Nó / Interface | Taxa | Prior. | Se falhar |
|---|---|---|---|---|---|
| GNSS RTK (WGS 84) | Posição global | OBC / UART | 5–10 Hz | P1 | Modo autônomo bloqueado; a teleoperação continua |
| IMU de 9 eixos | Orientação e aceleração (entra no EKF) | OBC / SPI ou UART | 100–200 Hz | P1 | O EKF degrada; autonomia bloqueada |
| Câmeras de navegação (low-light) | Vídeo para teleop e detecção de ArUco 4x4_100 | OBC / Ethernet IP ou GMSL2 | 15–30 fps | P1 | Sem visão: em teleop, o rover **para** |
| Câmera traseira ou de ré | Manobras em espaço apertado | OBC / Ethernet IP | 10–15 fps | P3 | Só perde conveniência |

### 2.4 Braço e garra

| Sensor | O que mede | Nó / Interface | Taxa | Prior. | Se falhar |
|---|---|---|---|---|---|
| Encoder absoluto em cada junta | Ângulo real da junta (não perde o home) | Nó braço STM32G4 / SPI, SSI ou RS-485 | 100 Hz | P1 | A junta trava e o braço congela |
| Fins de curso por junta | Limite mecânico atingido | Nó braço / GPIO (interrupção) | Evento | P1 | Bloqueia o movimento naquela direção |
| Corrente do motor da garra | Força de aperto (até 5 kg) | Nó braço / ADC | 50 Hz | P1 | Limita a força para não esmagar nem soltar a peça |
| Câmera da garra | Visão próxima da manipulação | OBC / USB com trava (< 1,5 m) ou IP | 15–30 fps | P2 | O operador usa as câmeras de navegação |

### 2.5 Enlace e payload

| Sensor / Monitor | O que mede | Nó / Interface | Taxa | Prior. | Se falhar |
|---|---|---|---|---|---|
| Qualidade do enlace (RSSI, SNR, perda, latência) | Saúde do rádio principal | OBC lê a API do rádio | 1 Hz | P1 | A base alerta o operador antes de o link cair |
| Heartbeats (base ↔ OBC ↔ RT-MCU) | Se cada parte está viva | Zenoh / UDP | 10–100 Hz | P1 | Ver a seção 4 (comportamento em falhas) |
| Sensores do payload | Específicos de cada prova | Módulo payload / CAN-FD (0x300–0x33F) | Por prova | P2 | Definidos quando as provas forem detalhadas |

---

## 3. Fluxo de comandos e telemetria

### 3.1 Visão geral

Os **comandos** descem da base até os motores. A **telemetria** sobe dos sensores até a base. O **vídeo** segue um caminho próprio (RTP), para não atrasar os comandos. O **E-Stop RF** não passa pela rede: ele atua direto no hardware.

```mermaid
flowchart LR
  subgraph BASE["Estação base"]
    OP["Operador<br/>joystick + painel"]
    PC["PC de operação<br/>ROS 2 / Zenoh"]
    EST["Transmissor E-Stop RF"]
  end

  subgraph ROVER["Rover"]
    RAD["Rádio + switch Gigabit"]
    OBC["OBC Jetson<br/>Camada 1"]
    RT["RT-MCU STM32H7<br/>Camada 2"]
    SEN["GNSS RTK, IMU,<br/>câmeras"]
    TR["Tração<br/>VESC / ODrive"]
    BR["Braço e garra<br/>STM32G4"]
    PL["Payload"]
    BMS["BMS / PDB"]
    KILL["Relé NF + contator<br/>Camada 4"]
  end

  OP --> PC
  PC <-->|"RF principal<br/>Ethernet / IP"| RAD
  RAD <-->|"Ethernet"| OBC
  SEN -->|"UART / SPI / Ethernet"| OBC
  OBC <-->|"UDP 5005<br/>heartbeat 50-100 Hz"| RT
  RT <-->|"CAN-FD"| TR
  RT <-->|"CAN-FD"| BR
  RT <-->|"CAN-FD"| PL
  BMS -->|"CAN-FD"| RT
  EST -.->|"Sub-GHz, fora da rede"| KILL
```

### 3.2 Caminho de um comando de tração

Do joystick até a roda, e a resposta de volta:

```mermaid
sequenceDiagram
  autonumber
  participant OP as Operador
  participant PC as PC base
  participant OBC as OBC Jetson
  participant RT as RT-MCU
  participant DRV as Driver de tração
  OP->>PC: move o joystick
  PC->>OBC: velocidade + heartbeat (Zenoh, 20-50 Hz)
  OBC->>OBC: confere modo e limites de velocidade
  OBC->>RT: comando por roda (UDP 5005)
  RT->>DRV: setpoint (CAN-FD 0x100-0x13F)
  DRV-->>RT: rpm, corrente, temperatura
  RT-->>OBC: odometria + estado da PDB (UDP)
  OBC-->>PC: telemetria (10 Hz) + vídeo (RTP)
  PC-->>OP: painel atualizado
```

### 3.3 Mensagens

Os nomes de tópico são sugestões e usam mensagens padrão do ROS 2 sempre que possível.

**Comandos (base → rover)**

| Mensagem | Tópico ROS 2 (sugestão) | Caminho | Taxa | Prioridade CAN-FD |
|---|---|---|---|---|
| Heartbeat da base | `/base/heartbeat` | PC → OBC | 10 Hz | — |
| Velocidade de tração | `/cmd_vel` (`geometry_msgs/Twist`) | PC → OBC → RT-MCU → tração | 20–50 Hz | 2 (alta) |
| Comando do braço e garra | `/arm/cmd` | PC → OBC → RT-MCU → braço | 20 Hz | 3 (média-alta) |
| Modo de operação (teleop / autônomo / parado) | `/rover/mode` | PC → OBC → RT-MCU (LEDs) | Evento | — |
| Alvos da autonomia (waypoints GNSS, ArUco) | `/mission/goal` | PC → OBC | Evento | — |
| Comando do payload | `/payload/cmd` | PC → OBC → RT-MCU → payload | Evento | 4 (média) |
| Zero torque / emergência | — (interno) | RT-MCU → todos os nós | Evento | 1 (crítica) |

**Telemetria (rover → base)**

| Mensagem | Tópico ROS 2 (sugestão) | Taxa enviada à base | Observação |
|---|---|---|---|
| Estado geral (modo, alarmes, potência ligada) | `/rover/status` | 2 Hz + imediato em alarme | Mensagem mais importante do painel |
| Pose fundida (EKF) | `/odometry/filtered` | 10 Hz | Internamente roda a 50 Hz |
| Posição GNSS | `/gnss/fix` (`sensor_msgs/NavSatFix`) | 1–5 Hz | |
| Bateria | `/battery` (`sensor_msgs/BatteryState`) | 1 Hz | SoC, tensão, corrente, temperatura |
| Diagnóstico de temperaturas e correntes | `/diagnostics` | 1 Hz | PDB, drivers, E-Box |
| Posição das juntas do braço | `/arm/joint_states` | 10 Hz | |
| Qualidade do enlace | `/link/quality` | 1 Hz | Para o operador e para o Telecom |
| Vídeo das câmeras | RTP H.264/H.265 | 15–30 fps | Fluxo separado da telemetria |

**Logs completos** de todos os sensores, em taxa máxima, ficam **gravados no OBC** (rosbag) e **não passam pelo rádio**. São baixados pela porta de debug depois da prova.

---

## 4. Comportamento em falhas

As proteções vão das mais lentas (software) às mais rápidas (hardware). Cada camada funciona mesmo que a de cima tenha travado.

| Falha | Quem detecta | Reação | Tempo |
|---|---|---|---|
| Link com a base cai (sem heartbeat da base) | OBC | Em teleop: velocidade zero e LED âmbar. Em autônomo: ver o ponto em aberto 1 | ~1 s |
| OBC trava (sem heartbeat do OBC) | RT-MCU (watchdog) | Envia **zero torque** a todos os nós | 300–500 ms |
| RT-MCU trava (sem comandos no CAN-FD) | Cada driver (timeout de comando) | O motor para sozinho | A configurar nos drivers |
| Operador aperta o E-Stop RF, ou o sinal Sub-GHz cai | Receptor E-Stop | Relé NF abre e o contator corta a potência | ≤ 1 s |
| Kill Switch acionado | Hardware (malha NF) | Corte total da potência, sem software | < 20 ms |
| Bateria baixa ou temperatura alta | BMS / RT-MCU | Alarme na base e limitação de potência | 1–2 s |
| Sensor P1 sem dados (GNSS, IMU, encoder) | OBC / nó responsável | Bloqueia a função que depende dele (ver seção 2) | < 1 s |

---

## 5. Estimativa de banda (para o Telecom)

Valores aproximados, só para dimensionamento inicial. Precisam ser medidos na bancada.

| Fluxo | Sentido | Banda estimada |
|---|---|---|
| Comandos + heartbeats | Subida | < 20 kbps |
| Telemetria (seção 3.3) | Descida | < 100 kbps |
| Vídeo, por câmera (H.264, 720p) | Descida | 1–4 Mbps |
| **Total com 2 câmeras ativas** | Descida | **≈ 3–8 Mbps** |

**Conclusão:** o vídeo é quem define a banda do rádio. Os comandos e a telemetria são pequenos, mas precisam de **baixa latência**, por isso devem ter prioridade sobre o vídeo (QoS no rádio e no switch).

---

## 6. Pontos em aberto

1. **Perda de link em modo autônomo:** confirmar no regulamento CIRC 2027 se o rover deve parar ou continuar a missão.
2. **Sensores de payload:** definir quando as provas forem detalhadas.
3. **Modelos dos componentes:** escolher GNSS RTK, IMU, encoders absolutos e sensores de corrente da PDB (com datasheet oficial, conforme a regra de componentes).
4. **Validação com o Telecom:** conferir a banda e a latência reais do rádio escolhido.
5. **Timeout dos drivers de tração:** definir o valor e testar na bancada.