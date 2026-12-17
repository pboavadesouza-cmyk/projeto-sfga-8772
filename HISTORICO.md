# Projeto SFGA-8772 · Histórico de versões

## v2.1.1 · 10/12/2026

- Sistema renomeado para Projeto SFGA-8772: menu, tela de login, título da janela, PDFs e atalho da área de trabalho.
- Instalação remove o atalho antigo da área de trabalho ao criar o novo.

## v2.1.0 · 04/12/2026

- CRM integrado: ficha do cliente com histórico de contatos, orçamentos e vendas.
- Registro de contatos por ligação, WhatsApp, visita, e-mail ou anotação, com retorno agendado.
- Tela de retornos com atrasados, hoje e próximos; contador no menu e retornos do dia no painel.
- Lembrete automático para orçamento sem resposta há 5 dias.
- Funil de vendas com arrastar e soltar entre Orçamento enviado, Em negociação, Ganho e Perdido.
- Carteira de clientes: vendedor responsável por cliente, cadastro protegido contra alteração de outros vendedores, troca de responsável só pelo administrador.
- Venda e comissão sempre com o vendedor responsável pelo cliente, mesmo quando outro vendedor atende; o atendente fica registrado.
- Cliente sem responsável entra na carteira de quem cadastrou ou de quem faturar primeiro.
- Lista de reativação de clientes há mais de 90 dias sem comprar.
- Relatório de desempenho por vendedor com taxa de fechamento e tempo médio para fechar.
- Importação de clientes não altera clientes da carteira de outro vendedor.

## v2.0.0 · 04/12/2026

- Nova versão a partir do QuiralTech 1.4.0, com nome e logo provisórios.
- Aplicativo de Windows: abre numa janela própria pelo atalho na área de trabalho, sem navegador. Instalação pelo `instalar.bat`.
- Servidor interno só no próprio computador, em porta sorteada a cada abertura, aceitando apenas a janela do sistema.
- Na primeira abertura, traz os dados do QuiralTech (banco, fotos e certificados) sem alterar a pasta antiga.
- PDFs e planilhas salvos em Downloads e abertos no programa padrão do Windows.
- NF-e: endereços da SEFAZ de todos os estados, com o autorizador de cada UF (próprio, SVRS ou SVAN) e as contingências SVC-AN e SVC-RS. Teste de comunicação também na contingência.
- Faturamento e numeração protegidos contra uso simultâneo: o estoque nunca fica negativo por dois faturamentos ao mesmo tempo e os números não se repetem.
- Senha padrão admin123 obrigatoriamente trocada no primeiro acesso; senhas com no mínimo 8 caracteres, letras e números.
- Bloqueio de 15 minutos depois de 5 senhas erradas.
- Usuário novo ou com senha redefinida troca a senha no primeiro acesso.
- Sessão expira em 12 horas.
- Excluir orçamento só pelo criador, gerente ou administrador; cancelar venda só gerente ou administrador.
- Backup completo em .zip (banco, fotos, certificados e chave) e backup automático diário, guardando os últimos 15.
- "Apagar demonstração" não apaga mais orçamentos e vendas reais: produtos e clientes de demonstração usados em registros reais ficam inativos.
- Chave PIX de celular sem +55 reconhecida corretamente; o cadastro da empresa mostra o tipo da chave identificada.
- Importação de fotos por link bloqueia endereços da rede interna.
- Visual mais limpo: menos brilho neon, cabeçalhos menores, sem a faixa de seção, sem botão de novo orçamento repetido, efeitos visuais desligados por padrão.
- Tela de orçamento: coluna de produto mais larga, empresa do item trocada logo abaixo do nome e só quando o produto existe em mais de uma empresa.
- Cartões de resumo sem texto cortado e menu lateral fixo na tela.
- Sem crédito de autoria visível nas telas do sistema.

## v1.4.0 · 27/11/2026

- Importação de clientes e fornecedores por planilha do Excel (.xlsx) ou .csv, com modelo para baixar.
- Reconhece planilhas de outros sistemas: títulos como CNPJ, CPF, Razão social, Fone, Celular, Município e Estado são identificados sozinhos.
- Conferência antes de gravar: mostra os cadastros novos, os que serão atualizados, os que já estão iguais e as linhas com erro, que podem ser baixadas numa planilha para corrigir.
- Cadastro com o mesmo CNPJ/CPF é atualizado só nos campos preenchidos; nada é apagado. Documento inválido ou repetido na planilha fica de fora.
- Ajusta os dados na entrada: CPF e CEP que perderam o zero à esquerda no Excel, telefone com DDD, e-mail, inscrição estadual ISENTO e nome do estado por extenso (Paraná vira PR).
- A exportação de clientes e fornecedores ganhou a coluna ID QuiralTech, que permite corrigir a base no Excel e subir de volta sem duplicar.

## v1.3.1 · 26/11/2026

- Correção: o sistema não abria depois da v1.3.0 porque faltavam na lista de instalação os componentes da nota fiscal (lxml, cryptography e certifi).
- O iniciar.bat avisa e para quando não consegue instalar os componentes, em vez de tentar abrir o sistema incompleto.

## v1.3.0 · 24/11/2026

- Base da emissão de NF-e direto com a SEFAZ, sem serviço pago: geração da chave de acesso, assinatura digital do XML com o certificado A1 e comunicação segura com a SEFAZ.
- Certificado digital A1 por empresa: envio do arquivo .pfx, senha guardada criptografada, conferência do titular, da validade e do CNPJ.
- Botão "Testar comunicação com a SEFAZ" no cadastro da empresa, que consulta o status do serviço no ambiente escolhido.
- Dados fiscais da empresa: regime tributário, ambiente (homologação ou produção, com confirmação), série e próximo número da NF-e.
- Endereço estruturado da empresa (logradouro, número, complemento, bairro, CEP, cidade, UF e código IBGE do município).
- Busca automática por CEP (ViaCEP) nos cadastros de empresas e clientes.
- A busca por CNPJ passa a trazer o código IBGE do município e o complemento.
- Código IBGE do município e complemento no cadastro de clientes.
- CEST e origem da mercadoria no cadastro de produtos e na importação por planilha.
- Aviso de vencimento do certificado no painel e na lista de empresas.

## v1.2.0 · 24/11/2026

- Busca automática pelo CNPJ nos cadastros de empresas, clientes e fornecedores: razão social, nome fantasia, endereço, cidade, UF, telefone, e-mail e inscrição estadual ativa no estado da empresa, ou ISENTO quando não há.
- Fonte principal CNPJ.ws, com a BrasilAPI de reserva; quando só a reserva responde, a inscrição estadual fica para preencher, sem ser presumida.
- Suporte ao CNPJ alfanumérico na validação, na máscara e na busca.
- Inscrição estadual no cadastro de fornecedores.
- Cadastro da empresa sem banco, agência e conta; o pagamento no orçamento sai só pela chave PIX com QR Code.
- No cadastro da empresa, o CNPJ vem primeiro e a sigla e a chave PIX são sugeridas a partir dele.
- Cores neon como padrão para empresas novas.
- Código reorganizado: cálculo do total do orçamento e exportação para Excel centralizados, imports no topo dos arquivos, sem comentários e sem estilos, macros e imports sem uso.

## v1.1.0 · 24/11/2026

- Produtos com fotos: galeria com várias imagens, escolha da foto principal e remoção.
- Peso (kg) e medidas (comprimento, largura e altura em cm) no cadastro de produtos.
- Importação de produtos por planilha do Excel, com escolha das empresas, atualização pelo código e download automático das fotos pelos links.
- Modelo de planilha para importação.
- Fotos na lista de produtos, na busca do orçamento, nos itens do orçamento e no PDF enviado ao cliente.
- PDF do orçamento com texto legível sobre qualquer cor de empresa e sem linhas de banco vazias.
- Peso e medidas na exportação de produtos para Excel.
- Número da versão no menu lateral e em Configurações › Sistema.
- O iniciar.bat confere e instala componentes novos a cada abertura.

## v1.0.0 · 23/11/2026

- Sistema multiempresa: vários CNPJs com orçamento, consulta de produtos e clientes unificados, e estoque, vendas e inventário separados por CNPJ.
- Orçamento com produtos de todas as empresas, salvamento automático, limite de desconto por vendedor, PDF com PIX e QR Code de cada empresa, envio por WhatsApp, duplicação, aprovação e venda perdida com motivo.
- Faturamento que separa o orçamento em uma venda por CNPJ e baixa o estoque de cada empresa.
- Cadastros de clientes, fornecedores, vendedores, grupos, condições de pagamento e produtos com preço, custo e tributação por empresa.
- Painel com vendas do dia e do mês, faturamento por empresa, orçamentos em andamento, atividades recentes, mais vendidos, estoque baixo e status do sistema.
- Relatórios de vendas por período com gráficos, curva ABC, comissões e vendas perdidas.
- Usuários com perfis de acesso, empresas, nome do sistema, backup e histórico de alterações.
- Visual QuiralTech com modo claro, escuro e automático, e opção de desligar os efeitos visuais.
