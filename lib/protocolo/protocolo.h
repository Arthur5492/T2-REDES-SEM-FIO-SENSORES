/*
 * Biblioteca: protocolo UDP compartilhado entre sensores e roteadores.
 *
 * Formato das mensagens (campos separados por ';'):
 *   Sensor -> Roteador : DATA;<origem>;<seq>;<rtt_anterior_ms>;<caminho>;<potencias_dbm>
 *   Roteador -> Pai    : DATA;<origem>;<seq>;<rtt_anterior_ms>;<caminho>;<potencias_dbm>
 *   Coletor -> Origem  : ACK;<origem>;<seq>
 *   Teste de rota      : CHECK_COLETOR;<id>   (resposta: ROTA_OK;<caminho> ou ROTA_MORTA)
 *
 * Este header é header-only: pode ser incluído por qualquer firmware sem gerar
 * símbolos duplicados na linkagem.
 */

#pragma once

#include <Arduino.h>

namespace protocolo {

// ===================== PARÂMETROS DA REDE =====================
const uint16_t UDP_PORT = 5000;

const char* const WIFI_PASS         = "senha1234";
const char* const PREFIXO_ROTEADOR  = "GRUPO_R";
const char* const PREFIXO_GRUPO     = "GRUPO_";
const char* const SSID_COLETOR      = "GRUPO_COLETOR";
const char* const SSID_COLETOR_LOCAL = "COLETOR_LOCAL";

// ===================== TAGS DO PROTOCOLO ======================
const char* const TAG_CHECK_COLETOR = "CHECK_COLETOR";
const char* const TAG_DATA          = "DATA";
const char* const TAG_ACK           = "ACK";
const char* const TAG_ROTA_OK       = "ROTA_OK";
const char* const TAG_ROTA_MORTA    = "ROTA_MORTA";

// ===================== LEITURA DE RESPOSTAS ===================
inline bool respostaRotaOk(const char* msg) {
  return strncmp(msg, TAG_ROTA_OK, strlen(TAG_ROTA_OK)) == 0 ||
         strncmp(msg, "PONG;OK", 7) == 0;
}

inline bool respostaRotaMorta(const char* msg) {
  return strncmp(msg, TAG_ROTA_MORTA, strlen(TAG_ROTA_MORTA)) == 0;
}

inline bool ehCheckColetor(const char* msg) {
  return strncmp(msg, TAG_CHECK_COLETOR, strlen(TAG_CHECK_COLETOR)) == 0;
}

inline bool ehPing(const char* msg) {
  return strncmp(msg, "PING", 4) == 0;
}

inline bool ehDados(const char* msg) {
  const size_t tamTag = strlen(TAG_DATA);
  return strncmp(msg, TAG_DATA, tamTag) == 0 && msg[tamTag] == ';';
}

// ===================== MONTAGEM DE MENSAGENS ==================
inline void montarCheckColetor(char* buf, size_t tam, const char* id) {
  snprintf(buf, tam, "%s;%s", TAG_CHECK_COLETOR, id);
}

// Mensagem criada pelo sensor: origem == id do próprio sensor.
inline void montarDadosSensor(char* buf, size_t tam, const char* id,
                              unsigned long seq, long rttAnteriorMs, long rssiPai) {
  snprintf(buf, tam, "%s;%s;%lu;%ld;%s;%ld",
           TAG_DATA, id, seq, rttAnteriorMs, id, rssiPai);
}

// Mensagem reencaminhada por um roteador (acrescenta o próprio ID e o RSSI do seu pai).
inline void montarDadosEncaminhados(char* buf, size_t tam, const char* origem,
                                    const char* seq, const char* rttAnterior,
                                    const char* caminho, const char* meuId,
                                    const char* potencias, long rssiMeuPai) {
  snprintf(buf, tam, "%s;%s;%s;%s;%s->%s;%s,%ld",
           TAG_DATA, origem, seq, rttAnterior, caminho, meuId, potencias, rssiMeuPai);
}

inline void montarAck(char* buf, size_t tam, const char* origem, const char* seq) {
  snprintf(buf, tam, "%s;%s;%s", TAG_ACK, origem, seq);
}

inline void montarAckSeq(char* buf, size_t tam, const char* origem, unsigned long seq) {
  snprintf(buf, tam, "%s;%s;%lu", TAG_ACK, origem, seq);
}

// ===================== IDENTIFICADORES DOS ROTEADORES =========
// Converte "R1"/"R2" (ou apenas "1"/"2") no número do roteador.
inline int numeroDoRoteador(const char* id) {
  const char* p = id;
  while (*p != '\0' && (*p < '0' || *p > '9')) {
    p++;
  }
  return atoi(p);
}

// Monta o SSID do AP do roteador a partir do número: 1 -> "GRUPO_R1".
inline void montarSsidRoteador(char* buf, size_t tam, int numero) {
  snprintf(buf, tam, "%s%d", PREFIXO_ROTEADOR, numero);
}

// Monta o SSID a partir de um ID textual: "R1" -> "GRUPO_R1", "S1" -> "GRUPO_S1".
inline void montarSsidDeId(char* buf, size_t tam, const char* id) {
  snprintf(buf, tam, "%s%s", PREFIXO_GRUPO, id);
}

}  // namespace protocolo
