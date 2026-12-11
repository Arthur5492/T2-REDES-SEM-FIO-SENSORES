/*
 * Firmware: SENSOR (S1 / S2)
 *
 * O ID do sensor não fica neste arquivo: ele é definido pelo platformio.ini
 * (-DSENSOR_ID="S1" ou -DSENSOR_ID="S2"), pois o comportamento é idêntico.
 *
 * Funcionalidades:
 * - Ordena os roteadores encontrados por potência de sinal (RSSI)
 * - Antes de aceitar um roteador como pai, testa com "CHECK_COLETOR" se ele
 *   REALMENTE fala com o Coletor (ROTA_OK) ou se é um caminho sem saída (ROTA_MORTA)!
 * - Se um roteador estiver sem saída (ex: R2 isolado), o sensor rejeita esse roteador
 *   mesmo que o RSSI dele seja forte e conecta automaticamente no outro roteador!
 *
 * Compatível com ESP8266 (ambiente padrão) e ESP32 (caso a placa seja trocada
 * no platformio.ini).
 */

#include <Arduino.h>
#include <protocolo.h>

#include <ESP8266WiFi.h>
#include <WiFiUdp.h>

#ifndef SENSOR_ID
  #error "SENSOR_ID nao definido. Compile com os ambientes primeiro."
#endif

// ===================== CONFIGURACAO DO SENSOR =====================
const unsigned long INTERVALO_ENVIO_MS = 1000; // 1 mensagem por segundo
const unsigned long TIMEOUT_TESTE_ROTA_MS = 600; // Fixo: nao muda com o nivel da investigacao
const int MARGEM_HISTERESE_DB          = 6;    // Margem minima em dB para trocar de pai

unsigned long timeoutAckMs = 600; // Padrao nivel 3 (3 s = 3 x 1 s)
int maxFalhasSeguidas      = 3;
bool histereseAtiva        = false;
bool baixaPotencia         = false; // Comando 'p': reduz o alcance para o teste de enlace instavel
// ==================================================================

struct CandidatoRoteador {
  String ssid;
  int rssi;
  int canal;
};

WiFiUDP udp;
uint32_t seqNum = 0;
long ultimoRttMs = -1;
String ssidPaiAtual = "";
int falhasSeguidas = 0;
unsigned long ultimoEnvioMs = 0;

// Pergunta ao roteador recém-conectado se ele tem caminho ativo até o Coletor
bool roteadorFalaComColetor() {
  IPAddress ipRoteador = WiFi.gatewayIP();
  if (ipRoteador == IPAddress(0, 0, 0, 0)) {
    return false;
  }

  while (udp.parsePacket() > 0) {
    udp.flush();
  }

  char pergunta[48];
  protocolo::montarCheckColetor(pergunta, sizeof(pergunta), SENSOR_ID);

  for (int tentativa = 0; tentativa < 2; tentativa++) {
    udp.beginPacket(ipRoteador, protocolo::UDP_PORT);
    udp.write((const uint8_t*)pergunta, strlen(pergunta));
    udp.endPacket();

    unsigned long inicio = millis();
    char buf[64];
    while (millis() - inicio < TIMEOUT_TESTE_ROTA_MS) {
      int tam = udp.parsePacket();
      if (tam > 0) {
        int lidos = udp.read(buf, sizeof(buf) - 1);
        buf[lidos] = '\0';

        if (protocolo::respostaRotaOk(buf)) {
          return true;
        }
        if (protocolo::respostaRotaMorta(buf)) {
          return false;
        }
      }
      delay(2);
    }
    delay(40);
  }
  return false;
}

bool conectarETestarRoteador(const String& ssidAlvo, int rssiScan) {
  Serial.printf("[%s] Conectando em %s (%d dBm) para testar caminho ate o Coletor...\n",
                SENSOR_ID, ssidAlvo.c_str(), rssiScan);
  WiFi.disconnect(false);
  delay(100);
  WiFi.begin(ssidAlvo.c_str(), protocolo::WIFI_PASS);

  unsigned long inicio = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - inicio) < 5500) {
    delay(200);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("[%s] Falha ao associar no Wi-Fi %s.\n", SENSOR_ID, ssidAlvo.c_str());
    return false;
  }

  delay(200);

  // Agora testa se esse roteador realmente chega no Coletor ou se dá em nada!
  if (roteadorFalaComColetor()) {
    ssidPaiAtual = ssidAlvo;
    falhasSeguidas = 0;
    Serial.printf("[%s] APROVADO! %s fala com o Coletor! (Meu IP=%s | Gateway=%s | RSSI=%d dBm)\n",
                  SENSOR_ID,
                  ssidPaiAtual.c_str(),
                  WiFi.localIP().toString().c_str(),
                  WiFi.gatewayIP().toString().c_str(),
                  WiFi.RSSI());
    return true;
  }

  Serial.printf("[%s] REJEITADO: %s tem sinal Wi-Fi, mas NAO fala com o Coletor (caminho sem saida)!\n",
                SENSOR_ID, ssidAlvo.c_str());
  WiFi.disconnect(false);
  return false;
}

// Escaneia todos os roteadores GRUPO_R*, ordena por potência (RSSI) e testa até achar um com rota válida!
void escolherEMudarRoteador() {
  Serial.printf("\n[%s] Escaneando roteadores disponiveis (%s*)...\n",
                SENSOR_ID, protocolo::PREFIXO_ROTEADOR);
  int n = WiFi.scanNetworks();

  CandidatoRoteador candidatos[10];
  int totalCandidatos = 0;

  for (int i = 0; i < n && totalCandidatos < 10; i++) {
    String ssid = WiFi.SSID(i);
    if (ssid.startsWith(protocolo::PREFIXO_ROTEADOR)) {
      candidatos[totalCandidatos].ssid  = ssid;
      candidatos[totalCandidatos].rssi  = WiFi.RSSI(i);
      candidatos[totalCandidatos].canal = WiFi.channel(i);
      Serial.printf("  [SCAN] Encontrado: %s (%d dBm, canal %d)\n",
                    ssid.c_str(), candidatos[totalCandidatos].rssi, candidatos[totalCandidatos].canal);
      totalCandidatos++;
    }
  }
  WiFi.scanDelete();

  if (totalCandidatos == 0) {
    Serial.printf("[%s] Nenhum roteador %s* encontrado no ar no momento.\n",
                  SENSOR_ID, protocolo::PREFIXO_ROTEADOR);
    return;
  }

  // Ordena do maior RSSI (sinal mais forte) para o menor
  for (int i = 0; i < totalCandidatos - 1; i++) {
    for (int j = i + 1; j < totalCandidatos; j++) {
      if (candidatos[j].rssi > candidatos[i].rssi) {
        CandidatoRoteador temp = candidatos[i];
        candidatos[i] = candidatos[j];
        candidatos[j] = temp;
      }
    }
  }

  // Com histerese ativa, mantem preferencia pelo pai atual salvo se outro for >= MARGEM_HISTERESE_DB melhor
  if (histereseAtiva && ssidPaiAtual.length() > 0) {
    int idxAtual = -1;
    for (int i = 0; i < totalCandidatos; i++) {
      if (candidatos[i].ssid == ssidPaiAtual) {
        idxAtual = i;
        break;
      }
    }
    if (idxAtual > 0 && candidatos[0].rssi < candidatos[idxAtual].rssi + MARGEM_HISTERESE_DB) {
      CandidatoRoteador atual = candidatos[idxAtual];
      for (int i = idxAtual; i > 0; i--) {
        candidatos[i] = candidatos[i - 1];
      }
      candidatos[0] = atual;
      Serial.printf("[%s][HISTERESE] Preferindo pai atual %s (%d dBm; margem %d dB).\n",
                    SENSOR_ID, atual.ssid.c_str(), atual.rssi, MARGEM_HISTERESE_DB);
    }
  }

  // Testa cada roteador em ordem de potência: só aceita aquele que realmente fala com o Coletor!
  for (int i = 0; i < totalCandidatos; i++) {
    if (conectarETestarRoteador(candidatos[i].ssid, candidatos[i].rssi)) {
      return; // Achou um roteador com caminho válido até o Coletor!
    }
  }

  Serial.printf("[%s] Nenhum dos roteadores encontrados tem caminho ate o Coletor no momento!\n", SENSOR_ID);
}

// Alterna niveis de deteccao de perda (1..4) e histerese (h) pelo Monitor Serial
void lerComandosSerial() {
  while (Serial.available() > 0) {
    char c = Serial.read();
    if (c == '1') {
      timeoutAckMs = 250;
      maxFalhasSeguidas = 1;
      falhasSeguidas = 0;
      Serial.println("\n[CONFIG] Nivel 1 ativo: 250 ms (1 falha, timeout 250 ms)");
    } else if (c == '2') {
      timeoutAckMs = 950;
      maxFalhasSeguidas = 1;
      falhasSeguidas = 0;
      Serial.println("\n[CONFIG] Nivel 2 ativo: 1 s (1 falha, timeout 950 ms)");
    } else if (c == '3') {
      timeoutAckMs = 600;
      maxFalhasSeguidas = 3;
      falhasSeguidas = 0;
      Serial.println("\n[CONFIG] Nivel 3 ativo: 3 s (3 falhas, timeout 600 ms)");
    } else if (c == '4') {
      timeoutAckMs = 600;
      maxFalhasSeguidas = 6;
      falhasSeguidas = 0;
      Serial.println("\n[CONFIG] Nivel 4 ativo: 6 s (6 falhas, timeout 600 ms)");
    } else if (c == 'h' || c == 'H') {
      histereseAtiva = !histereseAtiva;
      Serial.printf("\n[CONFIG] Histerese (%d dB): %s\n",
                    MARGEM_HISTERESE_DB, histereseAtiva ? "ATIVADA" : "DESATIVADA");
    } else if (c == 'p' || c == 'P') {
      baixaPotencia = !baixaPotencia;
      WiFi.setOutputPower(baixaPotencia ? 0.0f : 20.5f);
      Serial.printf("\n[CONFIG] Baixa potencia: %s\n", baixaPotencia ? "ATIVADA" : "DESATIVADA");
    }
  }
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("\n=== INICIANDO SENSOR " SENSOR_ID " ===");
  Serial.println("Comandos: '1'=250ms | '2'=1s | '3'=3s | '4'=6s | 'h'=histerese");

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
#if defined(ESP32)
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  WiFi.setSleep(false);
#endif

  udp.begin(protocolo::UDP_PORT);
  escolherEMudarRoteador();
  ultimoEnvioMs = millis();
}

void loop() {
  lerComandosSerial();

  unsigned long agora = millis();
  unsigned long periodos = (agora - ultimoEnvioMs) / INTERVALO_ENVIO_MS;
  if (periodos == 0) {
    return;
  }
  ultimoEnvioMs += periodos * INTERVALO_ENVIO_MS;

  // Conta tambem as mensagens que nao sairam durante o scan e a reconexao (perdas).
  seqNum += periodos;

  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("[%s][SEQ %lu] Sem associacao Wi-Fi. Buscando roteador com rota...\n",
                  SENSOR_ID, (unsigned long)seqNum);
    ultimoRttMs = -1;
    escolherEMudarRoteador();
    return;
  }

  long rssiPai = WiFi.RSSI();
  IPAddress ipPai = WiFi.gatewayIP();

  char mensagem[160];
  protocolo::montarDadosSensor(mensagem, sizeof(mensagem), SENSOR_ID,
                               (unsigned long)seqNum, ultimoRttMs, rssiPai);

  while (udp.parsePacket() > 0) {
    udp.flush();
  }

  unsigned long tEnvio = millis();
  udp.beginPacket(ipPai, protocolo::UDP_PORT);
  udp.write((const uint8_t*)mensagem, strlen(mensagem));
  udp.endPacket();

  Serial.printf("[%s][ENVIO] %s -> %s (%s)\n",
                SENSOR_ID, mensagem, ssidPaiAtual.c_str(), ipPai.toString().c_str());

  bool recebeuAck = false;
  bool rotaMortaDetectada = false;
  char bufferAck[64];
  char ackEsperado[32];
  protocolo::montarAckSeq(ackEsperado, sizeof(ackEsperado), SENSOR_ID, (unsigned long)seqNum);

  while (millis() - tEnvio < timeoutAckMs) {
    int tam = udp.parsePacket();
    if (tam > 0) {
      int lidos = udp.read(bufferAck, sizeof(bufferAck) - 1);
      bufferAck[lidos] = '\0';

      if (strncmp(bufferAck, ackEsperado, strlen(ackEsperado)) == 0) {
        ultimoRttMs = millis() - tEnvio;
        recebeuAck = true;
        falhasSeguidas = 0;
        Serial.printf("[%s][ACK] Recebido em %ld ms: %s\n", SENSOR_ID, ultimoRttMs, bufferAck);
        break;
      }
      // Se o roteador avisou que ficou sem saída (ROTA_MORTA), já troca na hora!
      if (protocolo::respostaRotaMorta(bufferAck)) {
        rotaMortaDetectada = true;
        break;
      }
    }
    delay(2);
  }

  if (rotaMortaDetectada) {
    ultimoRttMs = -1;
    Serial.printf("[%s][ROTA MORTA] %s informou que perdeu caminho ate o Coletor! Trocando agora...\n",
                  SENSOR_ID, ssidPaiAtual.c_str());
    ssidPaiAtual = "";
    escolherEMudarRoteador();
  } else if (!recebeuAck) {
    ultimoRttMs = -1;
    falhasSeguidas++;
    Serial.printf("[%s][TIMEOUT] Sem ACK de %s (%d/%d)\n",
                  SENSOR_ID, ssidPaiAtual.c_str(), falhasSeguidas, maxFalhasSeguidas);

    if (falhasSeguidas >= maxFalhasSeguidas) {
      Serial.printf("[%s][RECUPERACAO] Limite de falhas atingido! Buscando roteador com caminho ativo...\n",
                    SENSOR_ID);
      escolherEMudarRoteador();
    }
  }
}
