# Arquitetura do rover_circ_ares

Avaliação da arquitetura do repositório e diagrama dos componentes, feitos a
partir do código em `ros2/`, `tools/`, `rover_arm/` e `.github/workflows/`
(estado do commit `8ab049d`). Nada no diagrama existe só na documentação:
cada nó aponta para um launch file, nó ou script real.

## 1. Visão geral

O repositório tem quatro blocos independentes:

| Bloco | Onde | O que é |
|---|---|---|
| Workspace ROS 2 Jazzy | `ros2/` | 14 pacotes colcon: descrição do robô, simulação Gazebo, localização, SLAM, Nav2, cinemática rocker-bogie, driver dos servos LX-16A, teleoperação e segurança |
| Ferramentas de IA | `tools/rover_mcp_safe/`, `tools/rover_web/` | Proxy MCP restrito sobre o `ros-mcp-server` e um chat web (Render) que fala com o rover por um agente no PC |
| Braço robótico | `rover_arm/` | Firmware Arduino (PlatformIO) + scripts Python/C++ no N100 (visão, cinemática inversa, serial). Sem integração com ROS |
| Infra / docs | `Dockerfile`, `.devcontainer/`, `.github/workflows/`, `docs/site/`, `render.yaml` | Imagem Docker do workspace, CI, site Hugo, deploy do chat |

O princípio central, declarado em `tools/rover_mcp_safe/rover_mcp_safe.py` e
aplicado nos launch files, é: **a IA envia objetivos e lê estado; nunca
comanda os motores**. Toda velocidade passa por um único árbitro (`twist_mux`)
com um estop travado na frente.

## 2. Diagrama

```mermaid
flowchart LR
  %% ---------- Fora do ROS ----------
  subgraph WEB["Nuvem (render.yaml)"]
    browser["Navegador<br/>tools/rover_web/index.html"]
    server["server.py<br/>(Starlette, /chat, /agent)"]
    llm[("API LLM<br/>OpenAI-compatível (Groq)")]
  end

  subgraph PC["PC do rover / simulação"]
    agent["agent.py<br/>(WebSocket de saída)"]
    mcp["rover_mcp_safe<br/>(FastMCP + políticas)<br/>rover_tools.py"]
    desktop["Cliente MCP local<br/>(ollmcp / Claude etc.)"]
  end

  browser -- ws /chat --> server
  server -- HTTPS --> llm
  agent -- ws /agent --> server
  agent --> mcp
  desktop --> mcp

  %% ---------- Ponte ----------
  subgraph BRIDGE["rover_bringup/rosbridge.launch.py"]
    rosbridge["rosbridge_websocket :9090<br/>pub: /explore/resume, /ai/heartbeat<br/>actions: navigate_to_pose(s)"]
    rosapi["rosapi"]
    aiwd["rover_safety/ai_watchdog"]
  end

  mcp -- WebSocket --> rosbridge
  mcp -.-> rosapi
  rosbridge -- /ai/heartbeat --> aiwd

  %% ---------- Autonomia (simulação) ----------
  subgraph AUTO["Autonomia (só simulação: rover_gazebo/launch/gazebo.launch.py)"]
    explore["explore_lite<br/>(rover_slam/explore.launch.py)"]
    nav2["Nav2: planner + controller + BT<br/>rover_navigation"]
    smoother["velocity_smoother"]
    collision["collision_monitor"]
    slam["slam_toolbox ou AMCL<br/>rover_slam"]
    ekf["robot_localization EKF<br/>rover_localization"]
    rgbd["rtabmap rgbd_odometry<br/>rover_localization"]
  end

  rosbridge -- goals --> nav2
  rosbridge -- /explore/resume --> explore
  aiwd -- cancel_goal --> nav2
  aiwd -- /explore/resume=false --> explore
  explore -- navigate_to_pose --> nav2
  rgbd -- odom_rgbd --> ekf
  ekf -- odom→base_link --> slam
  slam -- /map, map→odom --> nav2
  nav2 -- cmd_vel_nav --> smoother
  smoother -- cmd_vel_smoothed --> collision

  %% ---------- Teleop ----------
  subgraph TELEOP["rover_teleop"]
    joy["joy_linux + teleop_twist_joy"]
    joyestop["joy_estop_node (R3)"]
    key["teleop_keyboard_node (ctrl+k)"]
  end

  %% ---------- Cadeia de comando comum ----------
  subgraph CMD["Cadeia de comando (sim: include/cmd_vel.launch.py · real: motor_controller.launch.py)"]
    latch["rover_safety/estop_latch"]
    mux["twist_mux<br/>config/twist_mux.yaml"]
    vel["vel_parser_node<br/>rover_motor_controller_cpp"]
  end

  collision -- "cmd_vel_nav_safe (prio 10)" --> mux
  key -- "cmd_vel_key (prio 90)" --> mux
  joy -- "cmd_vel_joy (prio 100)" --> mux
  joyestop -- /estop --> latch
  key -- /estop --> latch
  latch -- "/estop_latched (lock 255)" --> mux
  mux -- /cmd_vel --> vel

  %% ---------- Saídas ----------
  subgraph SIM["Simulação (rover_gazebo)"]
    parser["motors_command_parser_node"]
    gz["Gazebo Harmonic + ros2_control<br/>worlds/, rover_description"]
    gzbridge["ros_gz_bridge<br/>/scan /imu /camera/* /clock"]
  end

  subgraph REAL["Rover real (rover_bringup/rover.launch.py)"]
    ctrl["controller_node<br/>(watchdog 0.5 s)"]
    servos[["Servos LX-16A<br/>/dev/ttyUSB0"]]
    hokuyo[["Hokuyo urg_node<br/>/dev/ttyACM0"]]
  end

  vel -- "/motors_command<br/>(rover_msgs/MotorsCommand)" --> parser
  vel -- /motors_command --> ctrl
  parser --> gz
  ctrl -- serial --> servos
  gz --> gzbridge
  gzbridge -- /camera, /imu --> rgbd
  gzbridge -- /imu --> ekf
  gzbridge -- /scan --> slam
  gzbridge -- /scan --> collision

  %% ---------- Isolado ----------
  subgraph ARM["rover_arm (sem ROS)"]
    n100["N100: main.py / cam.py<br/>kinematics.cpp (ctypes)"]
    arduino[["Arduino: src/main.cpp"]]
  end
  n100 -- serial JSON --> arduino

  classDef safety fill:#fde2e2,stroke:#c0392b,color:#000
  classDef hw fill:#e8e8e8,stroke:#555,color:#000
  classDef ext fill:#e3f0ff,stroke:#2c6fbb,color:#000
  class latch,mux,aiwd,joyestop,collision,ctrl safety
  class servos,hokuyo,arduino hw
  class llm,browser ext
```

**Legenda**

- Vermelho: componentes de segurança (estop, árbitro de velocidade,
  watchdogs, collision monitor).
- Cinza (`[[ ]]`): hardware físico.
- Azul: fora do controle do repositório (navegador, provedor de LLM).
- Seta tracejada: só leitura/descoberta.
- `prio`: prioridade no `twist_mux` (maior vence); o lock `estop` (255)
  bloqueia todas as entradas, e o silêncio do `estop_latch` por 1 s também
  trava (fail-safe).
- O mesmo `vel_parser_node` alimenta a simulação e os servos reais.

## 3. Avaliação

### 3.1 Pontos fortes

1. **Um único caminho de velocidade, com árbitro e estop.** Só o `twist_mux`
   publica `/cmd_vel` (`ros2/rover_motor_controller_cpp/config/twist_mux.yaml`),
   Nav2 nunca escreve direto nele (`ros2/rover_navigation/launch/navigation.launch.py`,
   cadeia `cmd_vel_nav → velocity_smoother → collision_monitor → cmd_vel_nav_safe`),
   e o estop tem dono único (`ros2/rover_safety/rover_safety/estop_latch.py`),
   publicado com `transient_local` e a cada 0,2 s para que o lock do mux
   falhe fechado.
2. **Mesma cinemática em simulação e no hardware.** `vel_parser_node` é usado
   por `ros2/rover_gazebo/launch/include/cmd_vel.launch.py` e por
   `ros2/rover_motor_controller_cpp/launch/motor_controller.launch.py`; só o
   consumidor de `MotorsCommand` muda (`motors_command_parser_node` vs.
   `controller_node`). O contrato entre as camadas é uma mensagem pequena e
   explícita (`ros2/rover_msgs/msg/MotorsCommand.msg`).
3. **Defesa em profundidade para a IA.** Três camadas independentes:
   filtro de ferramentas e argumentos no proxy (`tools/rover_mcp_safe/rover_mcp_safe.py`,
   limite de 30 m em `rover_tools.py`), globs do rosbridge que só deixam
   publicar `/explore/resume` e `/ai/heartbeat` e só aceitam as ações
   `navigate_to_pose(s)` (`ros2/rover_bringup/launch/rosbridge.launch.py`), e o
   `ai_watchdog`, que cancela metas quando o heartbeat some
   (`ros2/rover_safety/rover_safety/ai_watchdog.py`).
4. **Watchdogs no driver.** `controller_node.cpp` valida o tamanho da mensagem,
   zera os motores após `cmd_timeout` e reenvia o zero a cada 100 ms porque o
   barramento não tem ack.
5. **Rede segura para o chat.** `tools/rover_web/agent.py` disca para fora;
   nenhuma porta do PC fica exposta. Segredos ficam no Render
   (`render.yaml`, `sync: false`).
6. **Responsabilidades bem separadas por pacote.** Cada pacote de
   `ros2/` tem um papel (tabela em `ros2/README.md`), e os launch files
   comentam as decisões não óbvias (ex.: por que o mapeamento do rtabmap não
   sobe junto com o slam_toolbox, em `gazebo.launch.py`).
7. **Bringup leve para o Raspberry Pi.** `rover_mcp_sim.launch.py` resolve
   `rover_gazebo` só em tempo de execução, sem depender dele no
   `package.xml`.

### 3.2 Riscos e problemas concretos

| # | Problema | Evidência | Impacto | Sugestão |
|---|---|---|---|---|
| 1 | **Os testes de ROS não rodam em CI.** O build Docker só faz `colcon build`; o workflow de testes só roda `tools/rover_mcp_safe/test_policy.py`. | `.github/workflows/docker-build.yml`, `.github/workflows/tests.yml`, `Dockerfile` (linha 23) | `test_vel_parser.cpp`, `test_estop_latch.py`, `test_ai_watchdog.py` e `test_joy_estop.py` (as peças de segurança) podem quebrar sem ninguém notar | Adicionar `colcon test && colcon test-result --verbose` ao job Docker |
| 2 | **Autonomia só existe na simulação.** `rover.launch.py` sobe Hokuyo, joystick e motores; não há localização, SLAM, Nav2 nem rosbridge no rover real. O EKF e o rgbd_odometry dependem de tópicos do `ros_gz_bridge`. | `ros2/rover_bringup/launch/rover.launch.py`, `ros2/rover_gazebo/launch/gazebo.launch.py` | A pilha validada no Gazebo não tem caminho para o hardware; integrar depois vai exigir refatorar launch files acoplados ao Gazebo | Extrair um launch de "autonomia" independente do simulador, parametrizado por fonte de sensores |
| 3 | **`gazebo.launch.py` concentra tudo.** O launch do simulador também sobe localização, SLAM/AMCL, Nav2, exploração, cadeia de comando e RViz. | `ros2/rover_gazebo/launch/gazebo.launch.py` (≈370 linhas) | Acoplamento alto: trocar o simulador ou reutilizar a autonomia exige mexer no pacote de simulação | Mesmo item 2: `gazebo.launch.py` só com Gazebo + bridge + spawn |
| 4 | **Código duplicado e morto.** `rover_motor_controller` (Python) reimplementa os dois nós C++ e não é usado por nenhum launch; `odometry_node` e `ground_truth_remapper_node` são compilados mas não são lançados. | `ros2/rover_motor_controller/`, `ros2/README.md`, `ros2/rover_gazebo/src/` (nenhuma referência em `launch/`) | Duas implementações da cinemática podem divergir; manutenção sem retorno | Remover ou mover para `archive/`; ou ligar o `wheel_odom` ao EKF se for desejado |
| 5 | **Conflito de porta serial no hardware.** Hokuyo e u-blox usam `/dev/ttyACM0`; não há regras udev. | `ros2/rover_bringup/config/urg_node_serial.yaml`, `ros2/rover_bringup/config/ublox.yaml` | Com os dois conectados, um driver abre o dispositivo errado | Regras udev com symlinks estáveis (`/dev/hokuyo`, `/dev/gnss`) |
| 6 | **Serviço systemd não bate com o fluxo Docker.** `rover.sh` faz `source /opt/ros/jazzy` e `~/ros2_ws` no host. | `ros2/rover_service/rover.service`, `ros2/rover_service/rover.sh` | O boot do rover real falha se o ROS só existir na imagem Docker | Subir o container pelo serviço, ou documentar a instalação nativa |
| 7 | **Documentação desatualizada sobre segurança.** `ros2/README.md` diz que `controller_node` não tem timeout e que os testes são só lint; o código já tem `cmd_timeout`, watchdog e gtests. | `ros2/README.md` ("Real rover: read before powering the motors", "Build and test") vs. `controller_node.cpp`, `vel_parser_node.cpp`, `test/test_vel_parser.cpp` | Quem lê a doc avalia mal o risco real | Atualizar o README junto com a auditoria de prontidão |
| 8 | **`ai_watchdog` só existe onde há rosbridge.** Correto hoje, mas está acoplado ao launch do rosbridge e não ao da IA. | `ros2/rover_bringup/launch/rosbridge.launch.py` | Se outro transporte de IA for adicionado, o watchdog pode ficar de fora | Manter a regra explícita (comentário já existe) ou mover para um launch "ai_access" |
| 9 | **`rover_arm` isolado.** Scripts com caminhos relativos (`./calculate_servo_angles.so`), serial direto, sem ROS nem testes. | `rover_arm/N100/main.py`, `rover_arm/N100/arm.py` | Não participa do estop nem do árbitro; não há como a IA ou o Nav2 coordenarem o braço | Se o braço entrar na missão, envolvê-lo num nó ROS atrás do mesmo estop |
| 10 | **Dependência de um fork em runtime.** O proxy MCP depende da API interna `ros_mcp.integration.register` e de `ros-mcp==3.1.2`. | `tools/rover_mcp_safe/rover_mcp_safe.py`, `.github/workflows/tests.yml` | Atualizar o `ros-mcp` pode quebrar o filtro de ferramentas silenciosamente | A versão já está fixada em CI; fixar também no setup local (`setup_ollmcp.sh`) |

### 3.3 Avaliação por critério

| Critério | Nota | Justificativa |
|---|---|---|
| Clareza de responsabilidades | Boa | Um pacote por papel; donos únicos para `/cmd_vel` e para o estop |
| Acoplamento | Médio | Contratos por tópico/mensagem são limpos, mas a autonomia está presa ao launch do Gazebo (itens 2 e 3) |
| Coesão | Boa | Pacotes pequenos e focados; exceção: `rover_gazebo` também orquestra a autonomia |
| Escalabilidade | Média | Trocar planner/controller é só um argumento; levar a autonomia ao hardware ou adicionar sensores exige reorganizar launch files |
| Testabilidade | Média-baixa | Existem testes unitários nas partes críticas, mas a CI não os executa (item 1); não há teste de integração dos launch files |
| Manutenibilidade | Média | Código comentado e com decisões explicadas; pesam a duplicação Python/C++, os nós não usados e a doc defasada |

## 4. Próximos passos recomendados (em ordem)

1. Rodar `colcon test` na CI (item 1): barato e protege as peças de segurança.
2. Atualizar `ros2/README.md` (item 7).
3. Separar a autonomia do launch do Gazebo (itens 2 e 3) antes de levar Nav2
   ao rover real.
4. Regras udev e serviço systemd coerente com Docker (itens 5 e 6).
5. Remover ou arquivar `rover_motor_controller` e os nós não lançados (item 4).
