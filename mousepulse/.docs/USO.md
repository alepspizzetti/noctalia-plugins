# Uso e diagnóstico

## Criar uma regra

1. Abra o painel pelo widget da barra ou execute `noctalia msg panel-open alepspizzetti/mousepulse:regras`.
2. Clique em **Nova regra** e selecione um aplicativo detectado. Se ele ainda não aparecer, receba uma notificação dele com o MousePulse habilitado e clique em **Atualizar lista**.
3. Opcionalmente, informe um texto que deve aparecer no título ou na mensagem.
4. Escolha o padrão, o número de repetições (1 a 5) e o intervalo (100 a 3000 ms).
5. Clique em **Testar vibração** e depois em **Salvar**.

As regras são analisadas na ordem em que aparecem; a primeira correspondência ativa prevalece. Desative uma regra no painel para pausá-la. Não há regras por padrão.

Regras novas usam o nome completo enviado na notificação, ignorando maiúsculas e minúsculas. O editor mostra o filtro por trecho das regras antigas como **Filtro anterior**. Selecione um aplicativo da lista para trocar esse filtro por um nome exato.

## Verificar uma notificação

Para adicionar `MousePulseTeste` à lista ou testar uma regra para esse aplicativo, use:

```sh
notify-send -a MousePulseTeste "Teste MousePulse" "Mensagem de teste"
```

Se a regra também tiver um filtro de texto, inclua esse texto no título ou no corpo. Algumas aplicações podem enviar um nome diferente daquele exibido em sua janela.

## Quando não vibrar

- Confirme que o plugin está habilitado e que a regra está ativa.
- Use **Testar vibração** no editor para distinguir uma falha no mouse de uma falha no filtro ou na origem da notificação.
- Confira Bluetooth, conexão e permissão de acesso ao `hidraw`; o caminho do dispositivo pode mudar após reconexão.
- Confira se o nome do aplicativo e o filtro de texto correspondem à notificação recebida.
- A captura cobre `org.freedesktop.Notifications.Notify`, não todos os tipos de alerta. Não Perturbe não é consultado.
- Um intervalo global de um segundo pode suprimir uma notificação próxima da anterior, e a fila tem capacidade limitada.

Evite registrar o conteúdo de notificações reais durante o diagnóstico. Não é necessário desativar o OpenLogi ou alterar seus botões para usar o plugin; a coexistência contínua ainda precisa de validação.

## Desativar

Em Noctalia, desabilite o plugin ou execute `noctalia msg plugins disable alepspizzetti/mousepulse`. As regras persistidas permanecem no diretório de dados do usuário.
