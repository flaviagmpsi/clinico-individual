"""O prontuário escrito à mão — um por participante, por sessão realizada (ADR-005, ADR-041, ADR-064).

**Rascunho até confirmar; congelado depois.** O texto vive em `VersaoProntuario`. Enquanto a versão não é
confirmada, é rascunho e se edita à vontade. Confirmada, não muda mais — nem pelo model, nem por SQL: a migração
de RLS põe um gatilho no banco.

**Editar é criar outra versão, em silêncio (ADR-075).** Para o psicólogo, a tela tem um botão "Editar" e nada
mais: sem motivo, sem falar em versão. Por baixo, cada edição grava uma versão nova e a anterior continua
guardada — é o que faz do prontuário meio de prova (Res. CFP 001/2009, Art. 4º, §2º), e o que o Manual do CFP
de 2025 pede de plataforma eletrônica: autenticidade do conteúdo.

Por enquanto, **um campo de texto livre** (decisão do usuário, Rodada 40). A IA, na etapa final (ADR-058), vai
preencher o mesmo rascunho.

Pendente não é gravado: é a sessão realizada cujo participante ainda não tem versão confirmada
(`prontuarios.servicos`).
"""

from django.core.exceptions import ValidationError
from django.db import models

from atendimentos.models import Consulta
from core.auditoria import Auditado
from core.generos import generizar
from core.models import TenantOwnedModel, exigir_mesmo_dono
from pacientes.models import Paciente


class VersaoCongelada(Exception):
    """Tentativa de alterar ou apagar uma versão de prontuário já confirmada."""


class Prontuario(Auditado, TenantOwnedModel):
    # `PROTECT` nos dois lados: prontuário tem guarda obrigatória e não sai junto com nada em silêncio (ADR-048).
    consulta = models.ForeignKey(Consulta, on_delete=models.PROTECT, related_name="prontuarios",
                                 verbose_name="sessão")
    paciente = models.ForeignKey(Paciente, on_delete=models.PROTECT, related_name="prontuarios")

    class Meta:
        verbose_name = "Prontuário"
        verbose_name_plural = "Prontuários"
        constraints = [
            models.UniqueConstraint(fields=["consulta", "paciente"], name="um_prontuario_por_participante_por_sessao"),
        ]

    def __str__(self) -> str:
        return f"Prontuário de {self.paciente} · {self.consulta}"

    def auditoria_titular(self):
        return self.paciente

    def clean(self):
        super().clean()
        exigir_mesmo_dono(
            self,
            consulta=self.consulta if self.consulta_id else None,
            paciente=self.paciente if self.paciente_id else None,
        )
        if self.consulta_id and self.paciente_id:
            if self.consulta.estado != Consulta.Estado.REALIZADA:
                raise ValidationError("Só sessão realizada tem prontuário.")
            if not self.consulta.caso.participacoes.filter(paciente_id=self.paciente_id).exists():
                raise ValidationError(generizar(self.paciente, "Esta paciente não participa desta sessão.",
                                                "Este paciente não participa desta sessão.",
                                                "Esta pessoa não participa desta sessão."))


class VersaoProntuario(Auditado, TenantOwnedModel):
    class Origem(models.TextChoices):
        MAO = "MAO", "Escrito à mão"
        IA = "IA", "Rascunho gerado com apoio de IA"

    prontuario = models.ForeignKey(Prontuario, on_delete=models.PROTECT, related_name="versoes")
    numero = models.PositiveSmallIntegerField("Versão")
    texto = models.TextField("Registro da sessão")
    # ADR-111: de onde veio o texto. Quem assina é o psicólogo nos dois casos — o prontuário é peça de defesa em
    # processo disciplinar (ADR-005), e saber como o texto nasceu é informação que vale ter guardada. Não muda
    # nada no documento impresso: é para quem escreveu, não para quem lê.
    origem = models.CharField("Origem do texto", max_length=3, choices=Origem.choices, default=Origem.MAO)
    # Não é mais pedido (ADR-075). Fica para as versões gravadas antes disso, que o têm.
    motivo = models.TextField("Motivo da correção", blank=True)
    confirmada_em = models.DateTimeField("Confirmada em", null=True, blank=True)

    class Meta:
        verbose_name = "Versão de prontuário"
        verbose_name_plural = "Versões de prontuário"
        ordering = ["numero"]
        constraints = [
            models.UniqueConstraint(fields=["prontuario", "numero"], name="numero_de_versao_unico"),
            models.UniqueConstraint(fields=["prontuario"], condition=models.Q(confirmada_em__isnull=True),
                                    name="um_rascunho_por_prontuario"),
        ]

    def __str__(self) -> str:
        return f"Versão {self.numero} · {self.prontuario}"

    def auditoria_titular(self):
        return self.prontuario.paciente

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, prontuario=self.prontuario if self.prontuario_id else None)
        if not (self.texto or "").strip():
            raise ValidationError({"texto": "Escreva o registro da sessão."})

    def save(self, *args, **kwargs):
        if not self._state.adding:
            confirmada_no_banco = (
                type(self).objects.filter(pk=self.pk).values_list("confirmada_em", flat=True).first())
            if confirmada_no_banco is not None:
                raise VersaoCongelada("Versão confirmada não se altera. Editar cria uma nova versão.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.confirmada_em is not None:
            raise VersaoCongelada("Versão confirmada de prontuário não se apaga.")
        return super().delete(*args, **kwargs)


class FichaDoProntuario(Auditado, TenantOwnedModel):
    """As partes do prontuário que são do **atendimento**, e não de uma sessão (ADR-079).

    A Res. CFP nº 001/2009 (Art. 2º) pede no prontuário: identificação; avaliação da demanda e definição dos
    objetivos do trabalho; evolução do trabalho; e registro de encaminhamento ou encerramento. A identificação já
    está no cadastro do paciente e a evolução são os registros de sessão (`Prontuario`). Faltavam as outras duas,
    que ficam aqui.

    **Só se acrescenta.** Cada vez que o texto muda, grava-se uma linha nova e a anterior fica guardada; a que vale
    é a mais recente. É a mesma garantia da versão confirmada (ADR-064), sem etapa de rascunho: nenhuma linha se
    altera nem se apaga, pelo model e por gatilho no banco.
    """

    paciente = models.ForeignKey(Paciente, on_delete=models.PROTECT, related_name="fichas_do_prontuario")
    demanda = models.TextField("Avaliação da demanda e objetivos do trabalho", blank=True)
    encerramento = models.TextField("Encaminhamento ou encerramento", blank=True)
    registrada_em = models.DateTimeField("Registrada em", auto_now_add=True)

    class Meta:
        verbose_name = "Ficha do prontuário"
        verbose_name_plural = "Fichas do prontuário"
        ordering = ["-registrada_em", "-pk"]

    def __str__(self) -> str:
        return f"Ficha do prontuário de {self.paciente} · {self.registrada_em:%d/%m/%Y %H:%M}"

    def auditoria_titular(self):
        return self.paciente

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, paciente=self.paciente if self.paciente_id else None)
        if not (self.demanda or "").strip() and not (self.encerramento or "").strip():
            raise ValidationError("Escreva a avaliação da demanda ou o registro de encerramento.")

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise VersaoCongelada("A ficha do prontuário não se altera. Editar grava uma nova.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise VersaoCongelada("A ficha do prontuário não se apaga.")


class TemaDeAnamnese(TenantOwnedModel):
    """Um bloco do roteiro de anamnese **do psicólogo** (ADR-101).

    Cada conta começa com os temas sugeridos em `prontuarios.temas` e mexe neles à vontade: acrescenta, renomeia,
    reordena e arquiva. É do psicólogo, não do paciente — o mesmo roteiro vale para todos os atendimentos dele, que
    é o que faz dele um roteiro. O que é de cada paciente é a **resposta**.

    Arquivar em vez de apagar: o tema que sai do roteiro pode ter resposta escrita em pacientes antigos, e apagá-lo
    levaria o texto junto. Arquivado, ele some da anamnese em branco e continua aparecendo onde já foi respondido.
    """

    titulo = models.CharField("Tema", max_length=120)
    ajuda = models.CharField("O que anotar aqui", max_length=255, blank=True)
    ordem = models.PositiveSmallIntegerField("Ordem", default=0)
    arquivado = models.BooleanField("Arquivado", default=False)
    # A chave do campo fixo que este tema substituiu, quando é um dos sugeridos. Vazia nos que o psicólogo criou.
    origem = models.CharField("Origem", max_length=40, blank=True, editable=False)

    class Meta:
        verbose_name = "Tema de anamnese"
        verbose_name_plural = "Temas de anamnese"
        ordering = ["ordem", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["psicologo", "titulo"], name="tema_de_anamnese_sem_repetir"),
        ]

    def __str__(self) -> str:
        return self.titulo


class Anamnese(Auditado, TenantOwnedModel):
    """A anamnese do paciente — um recurso **opcional**, para o psicólogo que trabalha com ela (ADR-085).

    Uma por paciente, preenchida pelo psicólogo na entrevista inicial e retomada quando ele quiser: é roteiro de
    trabalho, e por isso **se edita** — ao contrário do registro de sessão, que congela (ADR-064).

    Desde a ADR-101 ela não tem campo de tema nenhum: o roteiro é `TemaDeAnamnese`, do psicólogo, e o que mora aqui
    é a ligação com o paciente. O texto de cada bloco está em `RespostaDeAnamnese`.

    É dado clínico: auditada (a trilha guarda *que* temas mudaram, nunca o conteúdo), com RLS, e protege o
    paciente contra exclusão. **Não entra no prontuário geral** que se entrega ao paciente (ADR-080) — ver P-84.
    """

    paciente = models.OneToOneField(Paciente, on_delete=models.PROTECT, related_name="anamnese")

    class Meta:
        verbose_name = "Anamnese"
        verbose_name_plural = "Anamneses"

    def __str__(self) -> str:
        return f"Anamnese de {self.paciente}"

    def auditoria_titular(self):
        return self.paciente

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, paciente=self.paciente if self.paciente_id else None)

    @property
    def preenchidos(self) -> int:
        return sum(1 for r in self.respostas.all() if (r.texto or "").strip())


class RespostaDeAnamnese(TenantOwnedModel):
    """O que foi escrito sobre um tema, na anamnese de um paciente (ADR-101)."""

    anamnese = models.ForeignKey(Anamnese, on_delete=models.CASCADE, related_name="respostas")
    tema = models.ForeignKey(TemaDeAnamnese, on_delete=models.PROTECT, related_name="respostas")
    texto = models.TextField("Texto", blank=True)

    class Meta:
        verbose_name = "Resposta de anamnese"
        verbose_name_plural = "Respostas de anamnese"
        ordering = ["tema__ordem", "tema__pk"]
        constraints = [
            models.UniqueConstraint(fields=["anamnese", "tema"], name="uma_resposta_por_tema"),
        ]

    def __str__(self) -> str:
        return f"{self.tema} · {self.anamnese}"

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, anamnese=self.anamnese if self.anamnese_id else None,
                          tema=self.tema if self.tema_id else None)


class RascunhoAutomatico(Auditado, TenantOwnedModel):
    """O que está sendo escrito e ainda não foi salvo — na anamnese ou no registro de uma sessão (Etapa 6 da rodada
    de UX de 2026-12-14).

    A tela guarda sozinha, alguns segundos depois de a psicóloga parar de digitar, para uma queda de conexão ou uma
    aba fechada não levar o texto embora. Fica **no servidor**, com dono e RLS como todo dado clínico — nunca no
    navegador, que pode ser de outra pessoa ou de um computador compartilhado.

    **Não é registro.** Não vira versão do prontuário (ADR-005: a versão nasce quando ela salva), não entra no
    prontuário geral nem em exportação. Some quando ela salva a tela, quando cancela a edição e, esquecido, depois de
    30 dias (`prontuarios.rascunho_automatico`).

    `consulta` vazia é o rascunho da anamnese; preenchida, o do registro daquela sessão. `textos` guarda
    `{"texto": …}` no registro e `{"tema_<id>": …}` na anamnese — os mesmos nomes dos campos da tela.
    """

    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name="rascunhos_automaticos")
    consulta = models.ForeignKey(Consulta, on_delete=models.CASCADE, null=True, blank=True,
                                 related_name="rascunhos_automaticos", verbose_name="sessão")
    textos = models.JSONField("Textos", default=dict, blank=True)
    atualizado_em = models.DateTimeField("Guardado em", auto_now=True)

    class Meta:
        verbose_name = "Rascunho automático"
        verbose_name_plural = "Rascunhos automáticos"
        constraints = [
            models.UniqueConstraint(fields=["paciente"], condition=models.Q(consulta__isnull=True),
                                    name="um_rascunho_automatico_por_anamnese"),
            models.UniqueConstraint(fields=["paciente", "consulta"], condition=models.Q(consulta__isnull=False),
                                    name="um_rascunho_automatico_por_registro"),
        ]

    def __str__(self) -> str:
        return f"Rascunho automático · {self.paciente}"

    def auditoria_titular(self):
        return self.paciente

    def save(self, *args, **kwargs):
        # A trilha registra que um rascunho começou e que foi apagado — não cada gravação automática, que viria a
        # cada pausa na digitação e afogaria o que importa nela (ADR-057). O texto nunca entra na trilha.
        if self._state.adding:
            return super().save(*args, **kwargs)
        return super(Auditado, self).save(*args, **kwargs)

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, paciente=self.paciente if self.paciente_id else None,
                          consulta=self.consulta if self.consulta_id else None)
