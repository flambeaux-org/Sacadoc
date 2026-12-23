from django.views import View
from django.shortcuts import get_object_or_404, redirect
from django.contrib import messages
from django.middleware.csrf import get_token
from django.utils.html import format_html
from core.models import Activite, Structure
from core.views.base import CustomView
from outils.procedures.AR_ACTIVITE import Procedure as AR_ACT
from outils.procedures.AR_STRUCTURE import Procedure as AR_STR
from outils.procedures.DESARCHIVAGE import Procedure as DESAR


def Bouton_archive(request, url, css, icon, titre):
    """ Bouton d'archivage : formulaire POST avec jeton CSRF (une archive ne doit pas partir sur un simple lien) """
    return format_html(
        '<form method="post" action="{}" style="display:inline">'
        '<input type="hidden" name="csrfmiddlewaretoken" value="{}">'
        '<button type="submit" class="btn {} btn-sm" title="{}"><i class="{}"></i></button></form>',
        url, get_token(request), css, titre, icon)


class ToggleArchiveView(CustomView, View):
        """
        Vue pour archiver ou désarchiver une activité ou une structure de l'utilisateur.
        """
        procedure_class = None  # La procédure à exécuter
        type_objet = None  # "ACTIVITE" ou "STRUCTURE"

        def Get_structures_autorisees(self):
            if self.request.user.is_superuser:
                return Structure.objects_all.all()
            return self.request.user.get_structures_all()

        def post(self, request, idactivite=None, idstructure=None):
            # Récupère l'objet selon le type, parmi les structures de l'utilisateur
            structures = self.Get_structures_autorisees()
            if self.type_objet == "ACTIVITE":
                objet = get_object_or_404(Activite.objects_all, idactivite=idactivite, structure__in=structures)
                variable_key = "activite"
                redirect_url = "activites_liste"
            elif self.type_objet == "STRUCTURE":
                objet = get_object_or_404(structures, idstructure=idstructure)
                variable_key = "structure"
                redirect_url = "structures_liste"
            else:
                messages.error(request, "Type d'objet non défini.")
                return redirect(request.META.get("HTTP_REFERER", "/"))

            # Exécute la procédure
            proc = self.procedure_class()
            result = proc.Executer(variables={variable_key: objet})

            # Message succès
            messages.success(request, result)

            # Redirection spécifique
            return redirect(redirect_url)


class ToggleArchiveActivite(ToggleArchiveView):
    menu_code = "activites_liste"
    type_objet = "ACTIVITE"
    procedure_class = AR_ACT

class ToggleDesarchive(ToggleArchiveView):
    menu_code = "activites_liste"
    type_objet = "ACTIVITE"
    procedure_class = DESAR

class ToggleDesarchiveStructure(ToggleArchiveView):
    menu_code = "structures_liste"
    type_objet = "STRUCTURE"
    procedure_class = DESAR

class ToggleArchiveStructure(ToggleArchiveView):
    menu_code = "structures_liste"
    procedure_class = AR_STR
    type_objet = "STRUCTURE"
