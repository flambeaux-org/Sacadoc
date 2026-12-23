from parametrage.views import modeles_emails


def test_supprimer_get_form_ignore_form_class_fille():
    """Le form_class de la vue fille (Formulaire exigeant des kwargs) ne doit pas etre instancie pour une suppression."""
    vue = modeles_emails.Supprimer()
    vue.kwargs = {}
    assert vue.get_form().__class__.__name__ == "Form"
