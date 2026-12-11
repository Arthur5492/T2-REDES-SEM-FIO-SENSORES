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
├── coletor/
│   ├── coletor.py              # Coletor C (PC Linux): grava CSV e responde ACK
│   └── log_serial.py           # Logger serial com timestamps e envio de comandos
├── investigacao/               # medições e análise da investigação D
│   ├── rodar_testes.py         # testes automáticos pelas portas seriais
│   ├── analise.py              # gera as tabelas e os gráficos
│   ├── planta.py               # desenha a planta do local
│   ├── csv/                    # medições do coletor (tudo.csv é o original)
│   ├── logs/                   # logs seriais das placas e eventos dos testes
│   └── resultados/             # tabelas e gráficos gerados
├── requirements.txt            # dependências Python (platformio, pyserial e matplotlib)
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
- [`coletor/log_serial.py`](coletor/log_serial.py): logger serial com timestamp de
  milissegundos. Grava um arquivo de log e envia comandos digitados no terminal para a placa.

---

## Pré-requisitos

1. **PlatformIO Core** (CLI) ou a extensão **PlatformIO IDE** no VS Code, e `pyserial`
   (monitor serial via Python e `log_serial.py`):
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

# Logger serial com timestamp de milissegundos e envio de comandos
python coletor/log_serial.py --list
python coletor/log_serial.py <PORTA>                 # grava em logs/<porta>_<data>.log
python coletor/log_serial.py <PORTA> logs/s1.log     # caminho de log explícito
python coletor/log_serial.py <PORTA> --baud 115200
```

> No `log_serial.py`, digite o comando e pressione Enter para enviá-lo à placa. Use
> Ctrl+C para sair.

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

O modo de teste vem **desativado por padrão** em `src/roteador/main.cpp`
(`MODO_TESTE_SEM_PC` vale `0`, modo oficial com PC):

```cpp
#ifndef MODO_TESTE_SEM_PC
  #define MODO_TESTE_SEM_PC 0
#endif
```

Para ativar o modo de teste, faça uma destas alterações:

- acrescente `-DMODO_TESTE_SEM_PC=1` ao `build_flags` dos dois ambientes de roteador no
  `platformio.ini`;
- ou altere o valor padrão em `src/roteador/main.cpp` de `0` para `1`.

```ini
build_flags = -DROTEADOR_ID=\"R1\" -DMODO_TESTE_SEM_PC=1
```

1. **Grave o Roteador 1 (`R1`)**:
   ```bash
   pio run -e roteador_1 -t upload
   ```
   Neste modo, `R1` atua como Roteador + Coletor final (imprime a linha CSV no Monitor
   Serial a `115200` baud).
2. **Grave o Roteador 2 (`R2`)**:
   ```bash
   pio run -e roteador_2 -t upload
   ```
   `R2` se associa automaticamente ao `R1` (`GRUPO_R1`) e mantém o próprio AP (`GRUPO_R2`).
3. **Grave o Sensor (`S1`)**:
   ```bash
   pio run -e sensor_1 -t upload
   ```
   Teste desligar `R1` ou `R2`, ou forçar `S1` a passar por `S1 -> R2 -> R1`.

Para voltar ao modo oficial (com o PC), remova a macro `-DMODO_TESTE_SEM_PC=1` ou use
`-DMODO_TESTE_SEM_PC=0`.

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

3. **Grave `R1` e `R2` em modo oficial**: mantenha `MODO_TESTE_SEM_PC` em `0` (padrão)
   e grave:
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
  está enviando. No nível 3 (padrão), após 3 pacotes sem `ACK` (~3 s), o sensor escaneia e
  migra sozinho para o outro roteador.
- **Cenário 2 (cai o caminho direto de um roteador até o Coletor)**: no Monitor Serial do
  roteador (ex.: `R1`), digite `f` e pressione Enter. Ele para de ouvir o Coletor `C`,
  detecta a perda de `ACK`/heartbeat sozinho e passa a usar `R2` como pai
  (`S1 -> R1 -> R2 -> C`). Digite `f` novamente para restaurar.
- **Scan de ocupação do canal (Seção 4.2 item 4)**: digite `s` no Monitor Serial do
  roteador para listar as redes Wi-Fi vizinhas com canal e RSSI.

---

## Comandos seriais de teste

Digite o comando no Monitor Serial e pressione Enter. A placa aplica o comando na hora, sem
regravação.

| Placa    | Comando | Ação                                                   |
|----------|---------|--------------------------------------------------------|
| Sensor   | `1`     | Nível 1: timeout de 250 ms e 1 falha                   |
| Sensor   | `2`     | Nível 2: timeout de 950 ms e 1 falha                   |
| Sensor   | `3`     | Nível 3 (padrão): timeout de 600 ms e 3 falhas         |
| Sensor   | `4`     | Nível 4: timeout de 600 ms e 6 falhas                  |
| Sensor   | `h`     | Liga/desliga a histerese de 6 dB                       |
| Roteador | `f`     | Corta/restaura o caminho direto até o Coletor          |
| Roteador | `i`     | Isola/restaura o roteador (caminho sem saída)          |
| Roteador | `s`     | Lista as redes Wi-Fi vizinhas (canal e RSSI)           |

O sensor mostra o nível ativo nas linhas `[CONFIG]`. O roteador mostra o estado nas linhas
`[COMANDO SERIAL]`.

---

## Investigação: limiar de perda e histerese

O sensor pode mudar o limiar de detecção de perda e a histerese pelo Monitor Serial. Isto
permite comparar o tempo de recuperação sem regravar o firmware.

### Parâmetros

| Comando       | Timeout do ACK | Falhas até trocar | Tempo nominal             |
|---------------|----------------|-------------------|---------------------------|
| `1`           | 250 ms         | 1                 | 250 ms                    |
| `2`           | 950 ms         | 1                 | 1 s                       |
| `3` (padrão)  | 600 ms         | 3                 | 3 s                       |
| `4`           | 600 ms         | 6                 | 6 s                       |
| `h`           | —              | —                 | alterna histerese de 6 dB |

A histerese fica **desativada por padrão**. Com a histerese ativa, o sensor mantém o pai
atual se o outro candidato não for pelo menos 6 dB mais forte. Isto reduz a troca oscilante
entre `R1` e `R2`.

### Procedimento

1. Grave `R1`, `R2` e `S1`. Use o Modo 1 (sem PC) ou o Modo 2 (com Coletor).
2. Abra o logger no sensor:
   ```bash
   python coletor/log_serial.py <PORTA_SENSOR>
   ```
3. Selecione o nível com `1`–`4`. Ligue ou desligue a histerese com `h`.
4. Abra outro logger no roteador que atende o sensor:
   ```bash
   python coletor/log_serial.py <PORTA_ROTEADOR>
   ```
5. Cause uma falha controlada: desligue o roteador, ou use `f`/`i` no Monitor Serial dele.
6. Compare os carimbos de tempo das linhas `[TIMEOUT]`, `[RECUPERACAO]`, `[SCAN]` e
   `[HISTERESE]`.

### O que observar

- O tempo entre a falha e a linha `[RECUPERACAO]` deve ficar próximo do tempo nominal do
  nível.
- Níveis baixos recuperam rápido, mas podem trocar de pai por perda isolada de um `ACK`.
- Níveis altos evitam troca falsa, mas deixam o sensor mais tempo sem `ACK`.
- Com histerese ativa, o sensor só troca quando o novo pai é pelo menos 6 dB melhor.

O arquivo de log tem timestamp de milissegundos. Use-o para calcular os tempos e comparar
os níveis.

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
