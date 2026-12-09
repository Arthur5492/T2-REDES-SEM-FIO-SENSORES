# Rede de Sensores Sem Fio (DEC7563) — Estrutura PlatformIO

Projeto do Trabalho Prático migrado da Arduino IDE para o **PlatformIO**, com **um único
firmware para os dois sensores** (`S1`/`S2`) e **um único firmware para os dois
roteadores** (`R1`/`R2`). A única diferença entre as placas é o ID, definido por
`build_flags` no [`platformio.ini`](platformio.ini) — nenhum arquivo precisa ser editado
para gravar cada placa.

Requisitos do enunciado preservados:
- **Modo infraestrutura IEEE 802.11** (`WIFI_AP_STA` nos roteadores, `WIFI_STA` nos sensores);
- **Sub-redes distintas nos roteadores** (`10.0.1.1/24` em `R1`, `10.0.2.1/24` em `R2`);
- **Encaminhamento pelo programa do grupo** via UDP na porta `5000`;
- **Prevenção de laço** (`R1 <-> R2`) e **recuperação automática** nos dois cenários de falha;
- **Sensor compatível com ESP32 e ESP8266** (o ambiente padrão usa ESP8266/NodeMCU).

---

## Estrutura de Arquivos

```text
redes_t2/
├── platformio.ini              # ambientes sensor_1, sensor_2, roteador_1, roteador_2
├── src/
│   ├── sensor/main.cpp         # firmware único dos sensores (ID vem de SENSOR_ID)
│   └── roteador/main.cpp       # firmware único dos roteadores (ID vem de ROTEADOR_ID)
├── lib/
│   └── protocolo/
│       ├── protocolo.h         # constantes, tags e helpers das mensagens UDP
│       └── library.json
├── coletor/coletor.py          # Coletor C (PC Linux): grava CSV e responde ACK
├── requirements.txt            # dependências Python (platformio e pyserial)
├── .gitignore
└── README.md
```

- [`src/sensor/main.cpp`](src/sensor/main.cpp): envia 1 mensagem/segundo numerada, mede o RTT
  (ida e volta), lê o `WiFi.RSSI()` do pai e troca automaticamente entre `R1` e `R2` se parar
  de receber `ACK` ou receber `ROTA_MORTA`.
- [`src/roteador/main.cpp`](src/roteador/main.cpp): recebe pacotes dos filhos, anexa seu ID no
  caminho e o `WiFi.RSSI()` lido do próprio pai, encaminha ao pai e devolve o `ACK`.
  O número do ID (`R1` → `1`) define automaticamente o SSID (`GRUPO_R1`) e a sub-rede
  (`10.0.1.0/24`).
- [`lib/protocolo/protocolo.h`](lib/protocolo/protocolo.h): protocolo compartilhado
  (`CHECK_COLETOR`, `ROTA_OK`, `ROTA_MORTA`, `DATA;...`, `ACK;...`), para que os dois
  firmwares não dupliquem o formato das mensagens.
- [`coletor/coletor.py`](coletor/coletor.py): programa do Coletor `C` para rodar no Linux,
  gravando o CSV e respondendo `ACK`.

---

## Pré-requisitos

1. **PlatformIO Core** (CLI) ou a extensão **PlatformIO IDE** no VS Code, e `pyserial` (opcional para monitor serial via Python):
   ```bash
   pip install -r requirements.txt
   ```
2. Cabo USB e permissão de acesso à porta serial (`dialout` no Linux).
3. As plataformas são baixadas automaticamente no primeiro build:
   - `espressif8266` (sensores);
   - `espressif32` (roteadores).

---

## Ambientes e comandos

| Ambiente      | Placa / framework        | ID definido            |
|---------------|--------------------------|------------------------|
| `sensor_1`    | ESP8266 / NodeMCU v2     | `SENSOR_ID="S1"`       |
| `sensor_2`    | ESP8266 / NodeMCU v2     | `SENSOR_ID="S2"`       |
| `roteador_1`  | ESP32 / `esp32dev`       | `ROTEADOR_ID="R1"`     |
| `roteador_2`  | ESP32 / `esp32dev`       | `ROTEADOR_ID="R2"`     |

```bash
# Compilar um ambiente
pio run -e sensor_1
pio run -e sensor_2
pio run -e roteador_1
pio run -e roteador_2

# Compilar todos
pio run

# Gravar a placa conectada (ex.: S1)
pio run -e sensor_1 -t upload

# Abrir o Monitor Serial (115200 baud)
pio device monitor

# Alternativa via Python (pyserial), caso não tenha o `pio` global
# (use `python -m serial.tools.list_ports` para listar as portas; --exit-char 3 permite sair com Ctrl+C)
python -m serial.tools.miniterm <PORTA> 115200 --exit-char 3
```

> No VS Code, use o seletor de ambiente da barra inferior do PlatformIO e os botões
> **Build** / **Upload** / **Monitor**.

### Como o ID funciona

O `platformio.ini` passa o ID como macro de compilação:

```ini
[env:sensor_2]
extends = env:sensor_1
build_flags = -DSENSOR_ID=\"S2\"
```

Assim, `S1` e `S2` (bem como `R1` e `R2`) compartilham exatamente o mesmo `main.cpp`.
Para adicionar um `S3`, basta criar um novo ambiente:

```ini
[env:sensor_3]
extends = env:sensor_1
build_flags = -DSENSOR_ID=\"S3\"
```

---

## Modo 1: Testar só com as placas ESP32 (sem Hotspot no PC)

Usando **1 Sensor + 2 Roteadores (`R1` e `R2`)**, sem configurar o Hotspot no Linux:

1. O modo de teste vem **ativado por padrão** em `src/roteador/main.cpp`:
   ```cpp
   #ifndef MODO_TESTE_SEM_PC
     #define MODO_TESTE_SEM_PC 1
   #endif
   ```
2. **Grave o Roteador 1 (`R1`)**:
   ```bash
   pio run -e roteador_1 -t upload
   ```
   Neste modo, `R1` atua como Roteador + Coletor final (imprime a linha CSV no Monitor
   Serial a `115200` baud).
3. **Grave o Roteador 2 (`R2`)**:
   ```bash
   pio run -e roteador_2 -t upload
   ```
   `R2` se associa automaticamente ao `R1` (`GRUPO_R1`) e mantém o próprio AP (`GRUPO_R2`).
4. **Grave o Sensor (`S1`)**:
   ```bash
   pio run -e sensor_1 -t upload
   ```
   Teste desligar `R1` ou `R2`, ou forçar `S1` a passar por `S1 -> R2 -> R1`.

Para voltar ao modo oficial (com o PC), altere o valor padrão em
`src/roteador/main.cpp`:
```cpp
#define MODO_TESTE_SEM_PC 0
```
ou acrescente a macro ao `build_flags` dos dois ambientes de roteador no
`platformio.ini`:
```ini
build_flags = -DROTEADOR_ID=\"R1\" -DMODO_TESTE_SEM_PC=0
```

---

## Modo 2: Topologia completa (com Coletor C no Linux)

1. **No computador Linux (Coletor C)**, crie o Ponto de Acesso Wi-Fi (troque `wlan0`
   pelo nome da interface visto em `ip link show`):
   ```bash
   nmcli device wifi hotspot ifname wlan0 ssid GRUPO_COLETOR password senha1234 band bg channel 6
   ```
   *(O IP do computador nessa rede será `10.42.0.1`. Caso o firewall bloqueie a porta
   UDP `5000`, libere com `sudo ufw allow 5000/udp`.)*

2. **Rode o Coletor em Python**:
   ```bash
   python3 coletor/coletor.py
   # opcional: python3 coletor/coletor.py medicoes.csv
   ```

3. **Grave `R1` e `R2` em modo oficial**: ajuste `MODO_TESTE_SEM_PC` para `0`
   (veja a seção anterior) e grave:
   ```bash
   pio run -e roteador_1 -t upload
   pio run -e roteador_2 -t upload
   ```

4. **Grave os sensores**:
   ```bash
   pio run -e sensor_1 -t upload
   pio run -e sensor_2 -t upload
   ```

### Cenários de falha (Seção 2.3 item 7)

- **Cenário 1 (cai um roteador)**: desligue da tomada/USB o roteador pelo qual o sensor
  está enviando. Após 3 pacotes sem `ACK` (~3 s), o sensor escaneia e migra sozinho para o
  outro roteador.
- **Cenário 2 (cai o caminho direto de um roteador até o Coletor)**: no Monitor Serial do
  roteador (ex.: `R1`), digite `f` e pressione Enter. Ele para de ouvir o Coletor `C`,
  detecta a perda de `ACK`/heartbeat sozinho e passa a usar `R2` como pai
  (`S1 -> R1 -> R2 -> C`). Digite `f` novamente para restaurar.
- **Scan de ocupação do canal (Seção 4.2 item 4)**: digite `s` no Monitor Serial do
  roteador para listar as redes Wi-Fi vizinhas com canal e RSSI.

---

## Migração da Arduino IDE

| Antes (Arduino IDE)        | Agora (PlatformIO)                          |
|----------------------------|---------------------------------------------|
| `sensor_1/sensor_1.ino`    | `src/sensor/main.cpp` + `env:sensor_1`      |
| `sensor_2/sensor_2.ino`    | `src/sensor/main.cpp` + `env:sensor_2`      |
| `roteador_1/roteador_1.ino`| `src/roteador/main.cpp` + `env:roteador_1`  |
| `roteador_2/roteador_2.ino`| `src/roteador/main.cpp` + `env:roteador_2`  |
| `#define SENSOR_ID "S1"`   | `build_flags = -DSENSOR_ID=\"S1\"`          |
| `#define ROUTER_NUM 1`     | `build_flags = -DROTEADOR_ID=\"R1\"`        |

> Se a placa do sensor for trocada para ESP32, basta mudar `platform`/`board` do ambiente
> correspondente no `platformio.ini`: o `main.cpp` já seleciona `WiFi.h` ou
> `ESP8266WiFi.h` automaticamente.
