import json
import os

from setuptools import find_packages, setup

INDEX_URL = 'https://pypi-int.prozorro.sale/'

# TODO: filter only required packages not all for setup
with open(os.path.join(os.path.dirname(__file__), 'Pipfile.lock')) as pip_file:
    pipfile_json = json.load(pip_file)
    requirements, dependency_links = list(), list()
    for package, detail in pipfile_json['default'].items():
        markers = detail.get('markers', '')
        if markers:
            markers = f";{markers}"
        requirements.append(f"{package}{detail.get('version', '')}{markers}")
        if detail.get('index'):
            dependency_links.append(f'{INDEX_URL}{package}')

setup(
    name='mirror-clients',
    version_format='{tag}',
    setup_requires=['setuptools-git-version'],
    description='',
    packages=find_packages('src'),
    package_dir={'': 'src'},
    install_requires=requirements,
    dependency_links=dependency_links
)
