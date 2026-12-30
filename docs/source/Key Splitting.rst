.. _Key Splitting:

Key Splitting
=============
Consider the following code example:

.. code-block:: python

   class Pokemon(Registry, recursive=False):
       pass


   class Pikachu(Pokemon):
       pass


   class SurfingPikachu(Pikachu):
       pass

We can naively access the ``SurfingPikachu`` constructor via
``Pokemon["pikachu"]["surfingpikachu"]``.
We can also access the same constructor using dot or slash
notation from a single string. The query string will be split
on dots and slashes, then iteratively queried:

.. code-block:: python

   assert SurfingPikachu == Pokemon["pikachu"]["surfingpikachu"]
   assert SurfingPikachu == Pokemon["pikachu.surfingpikachu"]
   assert SurfingPikachu == Pokemon["pikachu/surfingpikachu"]


Literal keys
^^^^^^^^^^^^
Set :ref:`split_keys=False <split_keys>` for strings such as domain names or media types.

.. code-block:: python

   from autoregistry import RegistryDecorator

   handlers = RegistryDecorator(split_keys=False)


   @handlers(name="files.example.org", aliases="archive/v2")
   async def download(tab, directory):
       pass


   assert handlers["files.example.org"] is download
   assert handlers.get("archive/v2") is download
   assert "archive.v2" not in handlers

This setting affects how keys are registered and looked up. Subclasses still
register with their ancestors according to the ``recursive`` setting.
Such a registry no longer splits a query string, so nested entries are reached
by chaining lookups.
