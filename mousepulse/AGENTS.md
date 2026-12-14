# Orientações para agentes

- Preserve alterações preexistentes e siga as instruções do usuário. Não implemente código quando o pedido for somente análise ou planejamento.
- Leia o [README](README.md) e a documentação relevante em [.docs](.docs/) antes de alterar o comportamento. Atualize a documentação quando o comportamento ou a operação mudarem.
- Mantenha o serviço vinculado ao ciclo de vida do plugin no Noctalia. Preserve a configuração e os botões do OpenLogi; não troque ferramentas nem altere permissões do sistema sem necessidade e autorização dentro do escopo.
- Trate título e corpo das notificações como dados potencialmente sensíveis: não os grave em logs, arquivos de teste ou commits. Use dados sintéticos.
- Preserve as regras existentes e use um diretório `XDG_DATA_HOME` temporário para testes que escrevam configuração. Nenhuma regra deve ser ativada por padrão sem solicitação explícita.
- Mantenha o `catalog.toml` da raiz do repositório e o `mousepulse/plugin.toml` coerentes quando os metadados compartilhados mudarem.
- Antes de declarar a alteração pronta, execute na raiz do repositório `noctalia plugins lint ./mousepulse` e `python3 -m py_compile mousepulse/mousepulse.py` quando aplicável. Valide o comportamento afetado e relate o que não puder ser testado na sessão ou no hardware.
- Não declare vibração física apenas porque o dispositivo respondeu ao comando; confirme a percepção quando for necessário. Diferencie suporte Bluetooth de suporte por receptor Bolt e testes pontuais de convivência contínua com OpenLogi.
