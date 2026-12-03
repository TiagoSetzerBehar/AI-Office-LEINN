# Diagnóstico da Fase 1 (reprovada pelo fundador em 2026-11-13)

Alvo: `office/views/reference/office-reference-interior.png` + a imagem-alvo enviada em
2026-11-13 (`office/views/reference/alvo-fase1.webp`).

## Causas encontradas (verificadas no código e no GLB)

1. **A luz perde a faixa dinâmica no navegador.** O Blender calcula a luz em HDR, mas os
   lightmaps são salvos em WebP de 8 bits e **normalizados** (`lightMapIntensity = π · vmax`).
   Luz forte e sombra profunda são espremidas numa faixa curta → cena "lavada" e chapada.
   O render Cycles (`ideal.png`) é visivelmente melhor que a página pelo mesmo motivo.
2. **O desenho da luz é uniforme.** Muitas fontes de intensidade parecida, tudo aceso igual.
   A referência tem poucas zonas muito iluminadas, muitas zonas escuras e luzes "práticas"
   (pendentes, sancas, degraus, luminárias de mesa).
3. **Os materiais não são PBR completos.** As texturas da arquitetura são só a cor
   (difusa) clareada e com pouco contraste (piso com contraste 0,55). Não há mapas de
   normal nem de rugosidade na arquitetura (0 de 30 materiais próprios). O piso tem
   rugosidade fixa 0,24 → sem relevo e sem variação de brilho.
4. **Não existe reflexo de verdade.** O piso só reflete uma "sonda" de ambiente pré-calculada:
   não reflete luzes, pessoas e móveis. A referência é dominada pelo piso escuro espelhado.
5. **O vidro é opacidade, não vidro.** `transparent + opacity + DoubleSide + depthWrite false`
   → as camadas se somam e o vidro fica leitoso/branco (visível no print da sala).
6. **O fundo é uma foto de cidade (HDRI da Poly Haven) aplicada como céu.** Ela aparece
   desfocada nas janelas e, fora do prédio, vira "prédio flutuando sobre uma foto".
   Na visão geral, o fundo é preto vazio, e o prédio parece uma caixa isolada.
7. **As pessoas são primitivas** (cilindros e esferas): parecem bonecos de jogo antigo.
8. **Escala e composição:** o trecho é grande e vazio; o piso claro ocupa 60% da imagem;
   o forro do salão é um plano liso, sem vigas, caixões ou sancas aparentes.

## Obstáculos técnicos da stack atual (Blender → GLB → three.js no navegador)
- O navegador não faz path tracing em tempo real. **Fotorrealismo total só em imagem
  pré-renderizada.** Em tempo real dá para chegar a um nível "visualização arquitetônica
  boa", com luz pré-calculada em HDR + reflexos + materiais PBR.
- O Artifact não serve `.glb`/`.hdr` (contornado com base64 em `.json`) e limita cada
  arquivo a 15–16 MB → lightmaps e texturas precisam ser bem administrados.
- Não há bibliotecas CC0 de **pessoas realistas** sem login; a Poly Haven não tem
  cadeiras de escritório nem monitores.
- 4 CPUs para o bake: qualidade alta custa tempo (dezenas de minutos por iteração).
