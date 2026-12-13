################################################################################
#
# python-serial-asyncio-fast
#
################################################################################

PYTHON_SERIAL_ASYNCIO_FAST_VERSION = 0.14
PYTHON_SERIAL_ASYNCIO_FAST_SOURCE = pyserial-asyncio-fast-$(PYTHON_SERIAL_ASYNCIO_FAST_VERSION).tar.gz
PYTHON_SERIAL_ASYNCIO_FAST_SITE = https://files.pythonhosted.org/packages/17/06/eaf0093b95a6962b72b85d5bb712c3ade436ea5ad9967c3d0e0f6e476031
PYTHON_SERIAL_ASYNCIO_FAST_LICENSE = BSD-3-Clause
PYTHON_SERIAL_ASYNCIO_FAST_LICENSE_FILES = LICENSE.txt
PYTHON_SERIAL_ASYNCIO_FAST_SETUP_TYPE = setuptools

$(eval $(python-package))
