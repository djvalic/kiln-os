################################################################################
#
# python-nextion
#
################################################################################

PYTHON_NEXTION_VERSION = 2.0.0
PYTHON_NEXTION_SOURCE = nextion-$(PYTHON_NEXTION_VERSION).tar.gz
PYTHON_NEXTION_SITE = https://files.pythonhosted.org/packages/dc/fd/97ba3123df735624950c32c493d7dc3dfdb199b46577ceb9b9733b57768d
PYTHON_NEXTION_LICENSE = LGPL-3.0
PYTHON_NEXTION_LICENSE_FILES = LICENSE
PYTHON_NEXTION_SETUP_TYPE = setuptools

$(eval $(python-package))
