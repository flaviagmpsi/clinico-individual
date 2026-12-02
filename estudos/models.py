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


# ---------------------------------------------------------------- o mapa do caso (ADR-152)

class TipoDeCartao(models.TextChoices):
    """A lista fixa de tipos de cartão (ADR-152, item 4). O valor é a chave estável; o rótulo, o que a tela mostra."""

    RELATO = "relato", "Relato ou observação"
    HIPOTESE = "hipotese", "Hipótese"
    SINTESE = "sintese", "Síntese"
    PROGNOSTICO = "prognostico", "Prognóstico"
    INTERPRETACAO = "interpretacao", "Interpretação"
    REFERENCIA = "referencia", "Referência ou teoria"
    SUPERVISAO = "supervisao", "Questão para a supervisão"
    INTERVENCAO = "intervencao", "Possibilidade de intervenção"
    ATITUDE = "atitude", "Minha atitude clínica"
    RELACAO = "relacao", "Relação terapêutica"
    LIVRE = "livre", "Livre"


class _GeometriaForaDaTrilha:
    """Mover um cartão ou uma área não é mudar o que a psicóloga escreveu.

    Sem isto, cada arraste gravaria uma linha "alterou x, y" na trilha de auditoria, e a trilha de um quadro bem
    usado viraria ruído, escondendo justamente as alterações de conteúdo que ela existe para mostrar.
    """

    GEOMETRIA = frozenset({"x", "y", "largura", "altura", "recolhida", "area"})

    def _campos_alterados(self, update_fields):
        return [c for c in super()._campos_alterados(update_fields) if c not in self.GEOMETRIA]


class Quadro(Auditado, TenantOwnedModel):
    """Um quadro do caso. Cada paciente tem um principal; os outros têm nome ("Revisão após 6 meses")."""

    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name="quadros", verbose_name="Paciente")
    nome = models.CharField("Nome", max_length=80)
    principal = models.BooleanField("Principal", default=False)
    arquivado_em = models.DateTimeField("Arquivado em", null=True, blank=True)

    class Meta:
        verbose_name = "Quadro do caso"
        verbose_name_plural = "Quadros do caso"
        ordering = ["-principal", "criado_em"]
        constraints = [
            models.UniqueConstraint("paciente", condition=models.Q(principal=True),
                                    name="um_quadro_principal_por_paciente"),
        ]

    def __str__(self) -> str:
        return self.nome

    def clean(self):
        self.nome = " ".join((self.nome or "").split())
        if not self.nome:
            raise ValidationError({"nome": "Dê um nome ao quadro."})
        if self.paciente_id:
            exigir_mesmo_dono(self, paciente=self.paciente)

    def auditoria_titular(self):
        return self.paciente


class Area(_GeometriaForaDaTrilha, Auditado, TenantOwnedModel):
    """Um retângulo com título que agrupa cartões. Na vista Texto, vira um título de seção."""

    quadro = models.ForeignKey(Quadro, on_delete=models.CASCADE, related_name="areas")
    titulo = models.CharField("Título", max_length=80)
    x = models.IntegerField(default=0)
    y = models.IntegerField(default=0)
    largura = models.PositiveIntegerField(default=600)
    altura = models.PositiveIntegerField(default=400)
    recolhida = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Área do quadro"
        verbose_name_plural = "Áreas do quadro"
        ordering = ["y", "x"]

    def __str__(self) -> str:
        return self.titulo

    def clean(self):
        self.titulo = " ".join((self.titulo or "").split()) or "Área"
        exigir_mesmo_dono(self, quadro=self.quadro)

    def auditoria_titular(self):
        return self.quadro.paciente

    def contem(self, x: int, y: int) -> bool:
        return self.x <= x <= self.x + self.largura and self.y <= y <= self.y + self.altura


class Cartao(_GeometriaForaDaTrilha, Auditado, TenantOwnedModel):
    """Um pensamento sobre o caso, com tipo. Pode **crescer** e ganhar texto longo: ganha uma nota (ADR-152, 13).

    Como a nota, não se apaga: arquiva. A área não se escolhe à mão: é a que contém o centro do cartão, recalculada
    a cada movimento, como os grupos do Obsidian.
    """

    LARGURA_PADRAO = 240
    TAMANHO_DO_RESUMO = 70

    quadro = models.ForeignKey(Quadro, on_delete=models.CASCADE, related_name="cartoes")
    area = models.ForeignKey(Area, on_delete=models.SET_NULL, null=True, blank=True, related_name="cartoes")
    tipo = models.CharField("Tipo", max_length=20, choices=TipoDeCartao.choices, default=TipoDeCartao.LIVRE)
    texto = models.TextField("Texto", max_length=2000, blank=True)
    nota = models.OneToOneField(
        NotaDeEstudo, on_delete=models.SET_NULL, null=True, blank=True, related_name="cartao",
        verbose_name="Texto longo")
    x = models.IntegerField(default=0)
    y = models.IntegerField(default=0)
    largura = models.PositiveIntegerField(default=LARGURA_PADRAO)
    arquivado_em = models.DateTimeField("Arquivado em", null=True, blank=True)

    class Meta:
        verbose_name = "Cartão do quadro"
        verbose_name_plural = "Cartões do quadro"
        ordering = ["y", "x"]

    def __str__(self) -> str:
        return self.resumo

    def clean(self):
        self.texto = (self.texto or "").strip()
        if not self.texto and not self.nota_id:
            raise ValidationError({"texto": "Escreva alguma coisa no cartão."})
        if len(self.texto) > 2000:
            # O cartão é um pensamento curto; o que passa disso cabe no texto longo ("Abrir texto longo").
            raise ValidationError({"texto": "O cartão aceita até 2.000 caracteres. Para mais, abra o texto longo."})
        exigir_mesmo_dono(self, quadro=self.quadro, area=self.area, nota=self.nota)
        if self.area_id and self.area.quadro_id != self.quadro_id:
            raise ValidationError({"area": "A área é de outro quadro."})
        if self.nota_id and self.nota.paciente_id != self.quadro.paciente_id:
            raise ValidationError({"nota": "A nota é de outro paciente."})

    def auditoria_titular(self):
        return self.quadro.paciente

    @property
    def resumo(self) -> str:
        """O "título" do cartão: a primeira linha, curta. É como as setas o nomeiam na vista Texto."""
        base = self.texto or (self.nota.titulo if self.nota_id else "")
        linha = base.strip().split("\n", 1)[0].strip()
        if len(linha) <= self.TAMANHO_DO_RESUMO:
            return linha
        return linha[: self.TAMANHO_DO_RESUMO].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


class Seta(Auditado, TenantOwnedModel):
    """Uma ligação entre dois cartões, com rótulo livre; tracejada quando é dúvida (ADR-152, item 5).

    Auditada como o cartão: "sustenta" ou "contradiz" entre dois pensamentos clínicos também é conteúdo.
    """

    class Sentido(models.TextChoices):
        IDA = "ida", "De um para o outro"
        AMBOS = "ambos", "Nos dois sentidos"
        NENHUM = "nenhum", "Sem direção"

    quadro = models.ForeignKey(Quadro, on_delete=models.CASCADE, related_name="setas")
    origem = models.ForeignKey(Cartao, on_delete=models.CASCADE, related_name="setas_de_saida")
    destino = models.ForeignKey(Cartao, on_delete=models.CASCADE, related_name="setas_de_entrada")
    rotulo = models.CharField("Rótulo", max_length=60, blank=True)
    sentido = models.CharField(max_length=10, choices=Sentido.choices, default=Sentido.IDA)
    duvida = models.BooleanField("É uma dúvida", default=False)

    class Meta:
        verbose_name = "Seta do quadro"
        verbose_name_plural = "Setas do quadro"
        ordering = ["id"]

    def clean(self):
        self.rotulo = " ".join((self.rotulo or "").split())
        exigir_mesmo_dono(self, quadro=self.quadro, origem=self.origem, destino=self.destino)
        if self.origem_id == self.destino_id:
            raise ValidationError("A seta liga dois cartões diferentes.")
        if self.origem.quadro_id != self.quadro_id or self.destino.quadro_id != self.quadro_id:
            raise ValidationError("Os dois cartões precisam estar no mesmo quadro.")

    def auditoria_titular(self):
        return self.quadro.paciente
