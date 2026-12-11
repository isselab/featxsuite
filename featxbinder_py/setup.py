from setuptools import find_packages, setup

package_name = 'featxbinder_py'

setup(
    name=package_name,
    version='0.0.1',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools', 'py_pluginlib'],
    extras_require={
        'test': ['pytest'],
    },
    zip_safe=True,
    author='Jude Gyimah',
    author_email='jude.gyimah87@gmail.com',
    maintainer='Jude Gyimah',
    maintainer_email='jude.gyimah87@gmail.com',
    url='',
    download_url='',
    keywords=[],
    classifiers=[
        'Environment :: Console',
        'Intended Audience :: Developers',
        'License :: OSI Approved :: Apache Software License',
        'Programming Language :: Python',
    ],
    description='The base class a feature written in Python implements, and the host that '
                'binds those features as py_pluginlib plugins.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'featx_py_binder = featxbinder_py.binder:main',
        ],
    },
)
