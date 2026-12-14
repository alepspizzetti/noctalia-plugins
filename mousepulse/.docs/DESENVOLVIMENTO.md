# Desenvolvimento e validação

## Organização

O MousePulse é distribuído pela fonte `alepspizzetti-plugins`. A pasta `mousepulse/` contém o plugin e o `catalog.toml` da raiz do repositório descreve a entrada da fonte. Ao alterar identidade, versão ou dependências, mantenha os metadados coerentes entre catálogo e manifesto.

## Verificações básicas

Na raiz do repositório:

```sh
noctalia plugins lint ./mousepulse
python3 -m py_compile mousepulse/mousepulse.py
python3 -m unittest discover -s mousepulse/tests -v
```

O lint valida manifesto e referências suportadas, mas não substitui testes da interface, do D-Bus ou do dispositivo. A compilação Python verifica sintaxe, não a execução do monitor.

O teste automatizado usa um barramento D-Bus isolado, um receptor de notificações de teste e vibração simulada. Ele verifica que o receptor responde e que o monitor permanece conectado para processar duas chamadas `Notify` consecutivas.

## Validação funcional

Use uma regra e uma notificação de teste identificáveis, sem dados pessoais. Confira separadamente:

1. Abertura do painel, criação, edição, pausa, exclusão e persistência de regras.
2. Aplicativo e texto correspondentes e não correspondentes; primeira regra ativa; repetição e intervalo.
3. Botão de teste e vibração física. A resposta HID++ confirma que o comando foi aceito, mas não substitui a confirmação de que a vibração foi sentida.
4. Notificação real de teste até a vibração, conexão Bluetooth após reconexão e convivência com OpenLogi.
5. Ciclo de vida ao habilitar e desabilitar o plugin e comportamento após reiniciar a sessão.

Use um `XDG_DATA_HOME` temporário em testes automatizados para não modificar as regras pessoais. Nunca coloque conteúdos reais de notificações em logs ou fixtures. Não altere permissões HID, configuração do OpenLogi ou mapeamento de botões sem necessidade e autorização dentro do escopo da tarefa.

## Limites conhecidos

A detecção suporta MX Master 4 por Bluetooth; Bolt não foi implementado. O monitor recebe apenas chamadas padrão `Notify`, não consulta Não Perturbe e não garante cobertura de toasts internos do Noctalia. A interface e a convivência prolongada com OpenLogi não foram integralmente validadas. Verifique as capacidades efetivas do dispositivo antes de ampliar os padrões.
