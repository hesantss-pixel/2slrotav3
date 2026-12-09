---
titulo: Suboperadores do ROTAV3
doc: suboperadores
versao: 1.0
---

Estes são os serviços de outras empresas que o sistema ROTAV3 usa e que recebem dados. A {{NOME}} avisa as empresas clientes com pelo menos 15 dias de antecedência antes de incluir um serviço novo que receba dados pessoais.

| Serviço | Para que o ROTAV3 usa | O que recebe | Onde fica |
|---|---|---|---|
| **Google Firebase** (Authentication e Realtime Database) | Login dos usuários e banco de dados do sistema | Todos os dados do sistema: contas, pedidos, rotas, baixas, fotos e localizações | Estados Unidos |
| **Google Maps Platform** | Mapa e localização dos endereços no mapa | Endereço (rua, número, bairro, cidade, CEP) e coordenadas | Estados Unidos e servidores do Google pelo mundo |
| **Railway** | Servidor que calcula as rotas e recebe notas por e-mail e por integração | Pedidos da rota (coordenadas, peso, volumes, horários), notas recebidas e o resumo enviado ao assistente | {{RAILWAY_LOCAL}} |
| **ViaCEP** | Endereço a partir do CEP | Só o CEP | Brasil |
| **OpenStreetMap** (busca de endereços Nominatim) | Achar o ponto do endereço quando o Google não encontra | Só o endereço (rua, número, bairro, cidade). Não recebe nome nem nota | Europa |
| **OSRM** (com mapas do OpenStreetMap) | Distância e tempo pelas ruas entre os pontos | Só coordenadas (latitude e longitude). Não recebe nome, endereço nem nota | {{OSRM_LOCAL}} |
| **Groq** | Assistente de inteligência artificial | A pergunta digitada e um resumo da operação: número da nota, cidade, peso, tipo e totais. Não recebe nome, endereço, telefone ou documento | Estados Unidos |
| **Google (Gmail)** | Caixa de e-mail que recebe as notas fiscais enviadas para a entrada automática | Os e-mails e os arquivos das notas (XML) | Estados Unidos |
| **GitHub Pages** | Hospeda as páginas do site e do sistema | Não recebe dados da operação. Registra os acessos às páginas (endereço de internet e navegador), como qualquer site | Estados Unidos |

**O que não é suboperador:** os links de WhatsApp do sistema só abrem o seu próprio WhatsApp com uma mensagem pronta. Quem envia é você, pela sua conta.

Os mapas usam dados do Google e do OpenStreetMap (© colaboradores do OpenStreetMap).
