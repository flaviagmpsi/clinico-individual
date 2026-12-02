"""O caderno de estudo de caso (E11, ADR-148): notas da psicóloga, ligadas entre si e às sessões.

Não é prontuário e o paciente não vê. É **registro documental** pelo Manual do CFP (2025): sigilo, trilha de
auditoria e guarda de 5 anos — por isso a nota herda `Auditado` e não se apaga, só se arquiva.
"""

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower

from atendimentos.models import Consulta
from core.auditoria import Auditado
from core.models import TenantOwnedModel, exigir_mesmo_dono
from estudos import analisador
from pacientes.models import Paciente


class NotaDeEstudo(Auditado, TenantOwnedModel):
    paciente = models.ForeignKey(
        Paciente, on_delete=models.CASCADE, related_name="notas_de_estudo", verbose_name="Paciente")
    titulo = models.CharField("Título", max_length=120)
    texto = models.TextField("Texto", blank=True)
    # Arquivar no lugar de apagar (ADR-148): a guarda do registro documental só termina com o descarte da conta.
    arquivada_em = models.DateTimeField("Arquivada em", null=True, blank=True)

    class Meta:
        verbose_name = "Nota de estudo"
        verbose_name_plural = "Notas de estudo"
        ordering = ["titulo"]
        constraints = [
            # O título é o endereço da ligação `[[Título]]`. Sem diferenciar maiúsculas, e contando as arquivadas:
            # se o título de uma arquivada fosse liberado, as ligações antigas passariam a apontar para a nota nova.
            models.UniqueConstraint(
                Lower("titulo"), "paciente", name="nota_de_estudo_titulo_unico_por_paciente",
                violation_error_message="Já existe uma nota com este título para este paciente (talvez arquivada)."),
        ]

    def __str__(self) -> str:
        return self.titulo

    def clean(self):
        self.titulo = " ".join((self.titulo or "").split())
        motivo = analisador.motivo_de_titulo_invalido(self.titulo)
        if motivo:
            raise ValidationError({"titulo": motivo})
        if self.paciente_id:
            exigir_mesmo_dono(self, paciente=self.paciente)
            self._exigir_titulo_unico()

    def _exigir_titulo_unico(self):
        # A constraint com `Lower()` depende do idioma do banco: num banco com ctype "C", `lower('MÃE')` não vira
        # 'mãe' e o repetido passa. A comparação em Python vale em qualquer banco; a constraint fica como segunda camada.
        chave = self.titulo.casefold()
        outros = NotaDeEstudo.objects.filter(paciente_id=self.paciente_id).exclude(pk=self.pk)
        if any(titulo.casefold() == chave for titulo in outros.values_list("titulo", flat=True)):
            raise ValidationError({"titulo": "Já existe uma nota com este título para este paciente (talvez arquivada)."})

    def auditoria_titular(self):
        return self.paciente

    @property
    def arquivada(self) -> bool:
        return self.arquivada_em is not None


class Ligacao(TenantOwnedModel):
    """Uma `[[ligação]]` encontrada no texto de uma nota — **índice derivado**, refeito a cada salvamento.

    É o que o Obsidian mantém em memória: deixa "o que aponta para cá", as notas por criar e o grafo numa consulta
    simples. Não guarda trecho do texto: o contexto é lido da nota na hora de mostrar, para o conteúdo clínico
    morar num lugar só (o da nota, que é auditado).
    """

    origem = models.ForeignKey(NotaDeEstudo, on_delete=models.CASCADE, related_name="ligacoes_de_saida")
    posicao = models.PositiveSmallIntegerField("Ordem no texto")
    alvo = models.CharField("Destino como escrito", max_length=255)
    destino_nota = models.ForeignKey(
        NotaDeEstudo, on_delete=models.SET_NULL, null=True, blank=True, related_name="ligacoes_de_entrada")
    destino_consulta = models.ForeignKey(
        Consulta, on_delete=models.SET_NULL, null=True, blank=True, related_name="ligacoes_de_estudo")
    # Mais de um destino possível (duas sessões no mesmo dia sem hora; o mesmo título em dois participantes).
    ambigua = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Ligação"
        verbose_name_plural = "Ligações"
        ordering = ["origem", "posicao"]

    def clean(self):
        exigir_mesmo_dono(self, origem=self.origem, destino_nota=self.destino_nota,
                          destino_consulta=self.destino_consulta)


class EtiquetaDaNota(TenantOwnedModel):
    """Uma `#etiqueta` encontrada no texto — também derivada. `chave` é a forma sem maiúsculas, para agrupar."""

    nota = models.ForeignKey(NotaDeEstudo, on_delete=models.CASCADE, related_name="etiquetas")
    chave = models.CharField("Etiqueta", max_length=80)
    como_escrita = models.CharField("Como foi escrita", max_length=80)

    class Meta:
        verbose_name = "Etiqueta da nota"
        verbose_name_plural = "Etiquetas das notas"
        ordering = ["chave"]
        constraints = [models.UniqueConstraint("nota", "chave", name="etiqueta_unica_por_nota")]

    def clean(self):
        exigir_mesmo_dono(self, nota=self.nota)
