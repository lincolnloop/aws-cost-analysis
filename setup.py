from setuptools import setup, find_packages

setup(
    name='aws_cost_analysis',
    version='0.1.0',
    packages=find_packages(),
    install_requires=[
        'boto3',
        'mcp',  # Assuming this is a required dependency
    ],
    description='AWS Cost Analysis Tools',
    author='Your Name',
    author_email='your.email@example.com',
    classifiers=[
        'Programming Language :: Python :: 3',
        'License :: OSI Approved :: MIT License',
        'Operating System :: OS Independent',
    ],
)
