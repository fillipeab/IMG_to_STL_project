"""img_to_stl — imagem -> regiões/fronteiras/pontos (etapa 1) -> escala, texturas e relevo (etapa 2) -> análise e STL (etapa 3)."""
__version__ = "0.4.0"

from .config import PipelineConfig
from .etapa1_reconhecimento import Etapa1, Etapa1Config, ImageReader, PlanarMap
from .etapa2_texturas import Etapa2, Etapa2Config, TextureLibrary, TextureTransform, TransformedTexture
from .etapa3_finalizacao import Etapa3, Etapa3Config
from .pipeline import ImageToStl

__all__ = ["ImageToStl", "PipelineConfig", "Etapa1", "Etapa1Config", "Etapa2", "Etapa2Config", "Etapa3", "Etapa3Config", "ImageReader",
           "PlanarMap", "TextureLibrary", "TextureTransform", "TransformedTexture"]
